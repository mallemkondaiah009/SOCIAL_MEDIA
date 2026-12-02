import logging
import os
import tempfile

logger = logging.getLogger(__name__)

from django.core.cache import cache
from django.shortcuts import redirect, render
from django.views import View
from googleapiclient.errors import HttpError
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import VideoRecord, YouTubeAccount
from .serializers import (
    VideoRecordSerializer,
    VideoUpdateSerializer,
    VideoUploadSerializer,
    YouTubeAccountSerializer,
)
from .services import (
    build_embed_iframe,
    build_oauth_flow,
    delete_video,
    delete_video_comment,
    fetch_channel_info,
    fetch_channel_logo,
    fetch_channel_videos,
    fetch_video_comments,
    fetch_video_statistics,
    post_video_comment,
    update_video,
    update_video_comment,
    upload_video,
)


class VideoUploadPageView(View):
    """Render the video upload and management page."""

    def get(self, request):
        return render(request, 'youtube/video_upload.html')


class YouTubeAccountsPageView(View):
    """Render the YouTube accounts page."""

    def get(self, request):
        return render(request, 'youtube/youtube_accounts.html')


class YouTubeAuthView(APIView):
    """Start the Google OAuth 2.0 flow for YouTube."""

    def get(self, request):
        flow = build_oauth_flow()
        authorization_url, state = flow.authorization_url(
            access_type='offline',
            include_granted_scopes='true',
            prompt='consent',
        )
        request.session['youtube_oauth_state'] = state
        if getattr(flow, 'code_verifier', None):
            request.session['youtube_code_verifier'] = flow.code_verifier
            cache.set(f'yt_pkce_{state}', flow.code_verifier, timeout=600)

        if request.query_params.get('mode') == 'json':
            return Response({'auth_url': authorization_url})
        return redirect(authorization_url)


class YouTubeCallbackView(APIView):
    """Handle Google OAuth 2.0 callback and store credentials."""

    def get(self, request):
        state = request.query_params.get('state') or request.session.get('youtube_oauth_state')
        flow = build_oauth_flow(state=state)
        code_verifier = request.session.get('youtube_code_verifier') or (
            cache.get(f'yt_pkce_{state}') if state else None
        )
        if code_verifier:
            flow.code_verifier = code_verifier
            if state:
                cache.delete(f'yt_pkce_{state}')

        flow.fetch_token(authorization_response=request.build_absolute_uri())
        creds = flow.credentials

        channel_id, channel_title, channel_logo_url = fetch_channel_info(creds)
        defaults = {
            'channel_title': channel_title,
            'channel_logo_url': channel_logo_url,
            'is_active': True,
            'access_token': creds.token,
            'token_uri': creds.token_uri or 'https://oauth2.googleapis.com/token',
            'scopes': ' '.join(creds.scopes or []),
        }
        if creds.refresh_token:
            defaults['refresh_token'] = creds.refresh_token

        account, _ = YouTubeAccount.objects.update_or_create(
            channel_id=channel_id,
            defaults=defaults,
        )
        try:
            _sync_account_videos(account)
        except Exception:
            logger.exception('Failed to sync videos on OAuth callback')
        return redirect('/youtube-accounts/')


def _sync_account_videos(account):
    """Sync uploaded videos from YouTube into VideoRecord for the given account."""
    for item in fetch_channel_videos(account):
        VideoRecord.objects.update_or_create(
            youtube_video_id=item['youtube_video_id'],
            defaults={
                'account': account,
                'title': item['title'],
                'description': item['description'],
                'privacy_status': item['privacy_status'],
                'youtube_url': item['youtube_url'],
                'embed_code': item['embed_code'],
            },
        )


class YouTubeAccountListView(APIView):
    """List active connected YouTube channels."""

    def get(self, request):
        accounts = list(YouTubeAccount.objects.filter(is_active=True))
        for account in accounts:
            if not account.channel_logo_url:
                try:
                    logo_url = fetch_channel_logo(account)
                    if logo_url:
                        account.channel_logo_url = logo_url
                        account.save(update_fields=['channel_logo_url'])
                except Exception:
                    pass
        return Response(YouTubeAccountSerializer(accounts, many=True).data)


class YouTubeAccountDetailView(APIView):
    """Mark a YouTube channel inactive (soft disconnect) while keeping its records."""

    def delete(self, request, pk):
        account = YouTubeAccount.objects.filter(pk=pk, is_active=True).first()
        if not account:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        account.is_active = False
        account.access_token = ''
        account.refresh_token = ''
        account.save(update_fields=['is_active', 'access_token', 'refresh_token', 'updated_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)


class VideoListCreateView(APIView):
    """List uploaded YouTube videos or upload a new video."""

    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        force_sync = request.query_params.get('sync') == '1'
        for account in YouTubeAccount.objects.filter(is_active=True):
            if force_sync or not account.videos.exists():
                try:
                    _sync_account_videos(account)
                except Exception:
                    logger.exception('Failed to sync videos on list request')

        videos = list(VideoRecord.objects.select_related('account').filter(account__is_active=True))
        for video in videos:
            if not video.embed_code:
                video.embed_code = build_embed_iframe(video.youtube_video_id)
                video.save(update_fields=['embed_code'])

        serialized = VideoRecordSerializer(videos, many=True).data

        stats_by_id = {}
        by_account = {}
        for video in videos:
            by_account.setdefault(video.account_id, (video.account, []))[1].append(
                video.youtube_video_id
            )

        for account, ids in by_account.values():
            try:
                stats_by_id.update(fetch_video_statistics(account, ids))
            except Exception:
                pass

        for item in serialized:
            stats = stats_by_id.get(item['youtube_video_id'], {})
            item['view_count'] = stats.get('view_count', 0)
            item['like_count'] = stats.get('like_count', 0)
            item['comment_count'] = stats.get('comment_count', 0)

        return Response(serialized)

    def post(self, request):
        serializer = VideoUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        account_id = data.get('account_id')
        if account_id:
            account = YouTubeAccount.objects.filter(pk=account_id, is_active=True).first()
        else:
            account = YouTubeAccount.objects.filter(is_active=True).first()

        if not account:
            return Response(
                {'detail': 'No YouTube channel connected. Connect a channel first.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        uploaded_file = data['video']
        _, ext = os.path.splitext(uploaded_file.name)
        suffix = ext or '.mp4'

        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                for chunk in uploaded_file.chunks():
                    tmp.write(chunk)
                tmp_path = tmp.name

            yt_response = upload_video(
                account=account,
                file_path=tmp_path,
                title=data['title'],
                description=data['description'],
                privacy_status=data['privacy_status'],
            )
        except HttpError as exc:
            return Response(
                {'detail': f'YouTube API error: {exc.reason}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

        video_id = yt_response['id']
        embed_code = yt_response.get('player', {}).get('embedHtml') or build_embed_iframe(video_id)
        record = VideoRecord.objects.create(
            account=account,
            youtube_video_id=video_id,
            title=data['title'],
            description=data['description'],
            privacy_status=data['privacy_status'],
            youtube_url=f'https://youtu.be/{video_id}',
            embed_code=embed_code,
        )
        return Response(VideoRecordSerializer(record).data, status=status.HTTP_201_CREATED)


class VideoDetailView(APIView):
    """Update or delete a video on YouTube and sync the local record."""

    def patch(self, request, youtube_video_id):
        record = VideoRecord.objects.select_related('account').filter(
            youtube_video_id=youtube_video_id
        ).first()
        if not record:
            return Response({'detail': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = VideoUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            update_video(
                account=record.account,
                youtube_video_id=youtube_video_id,
                title=data['title'],
                description=data['description'],
                privacy_status=data['privacy_status'],
            )
        except HttpError as exc:
            return Response(
                {'detail': f'YouTube API error: {exc.reason}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        record.title = data['title']
        record.description = data['description']
        record.privacy_status = data['privacy_status']
        record.save(update_fields=['title', 'description', 'privacy_status'])
        return Response(VideoRecordSerializer(record).data)

    def delete(self, request, youtube_video_id):
        record = VideoRecord.objects.select_related('account').filter(
            youtube_video_id=youtube_video_id
        ).first()
        if not record:
            return Response({'detail': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)

        try:
            delete_video(record.account, youtube_video_id)
        except HttpError as exc:
            return Response(
                {'detail': f'YouTube API error: {exc.reason}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        record.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class VideoCommentsView(APIView):
    """List or post comments for a YouTube video."""

    def get(self, request, youtube_video_id):
        record = VideoRecord.objects.select_related('account').filter(
            youtube_video_id=youtube_video_id
        ).first()
        if not record:
            return Response({'detail': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)

        try:
            data = fetch_video_comments(record.account, youtube_video_id)
        except HttpError as exc:
            return Response(
                {'detail': f'YouTube API error: {exc.reason}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(data)

    def post(self, request, youtube_video_id):
        record = VideoRecord.objects.select_related('account').filter(
            youtube_video_id=youtube_video_id
        ).first()
        if not record:
            return Response({'detail': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)

        text = (request.data.get('text') or '').strip()
        if not text:
            return Response({'detail': 'Comment text is required.'}, status=status.HTTP_400_BAD_REQUEST)

        parent_id = request.data.get('parent_id') or None
        try:
            comment = post_video_comment(record.account, youtube_video_id, text, parent_id=parent_id)
        except HttpError as exc:
            return Response(
                {'detail': f'YouTube API error: {exc.reason}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(comment, status=status.HTTP_201_CREATED)


class VideoCommentDetailView(APIView):
    """Edit or delete a specific YouTube comment or reply."""

    def patch(self, request, youtube_video_id, comment_id):
        record = VideoRecord.objects.select_related('account').filter(
            youtube_video_id=youtube_video_id
        ).first()
        if not record:
            return Response({'detail': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)

        text = (request.data.get('text') or '').strip()
        if not text:
            return Response({'detail': 'Comment text is required.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            updated = update_video_comment(record.account, comment_id, text)
        except HttpError as exc:
            return Response(
                {'detail': f'YouTube API error: {exc.reason}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(updated)

    def delete(self, request, youtube_video_id, comment_id):
        record = VideoRecord.objects.select_related('account').filter(
            youtube_video_id=youtube_video_id
        ).first()
        if not record:
            return Response({'detail': 'Video not found.'}, status=status.HTTP_404_NOT_FOUND)

        try:
            delete_video_comment(record.account, comment_id)
        except HttpError as exc:
            return Response(
                {'detail': f'YouTube API error: {exc.reason}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

import os
import tempfile

import requests
from django.shortcuts import render
from django.views import View
from googleapiclient.errors import HttpError
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from linkedin.models import LinkedInAccount, LinkedInPost
from linkedin.services import build_linkedin_embed_iframe, upload_linkedin_video
from youtube.models import VideoRecord, YouTubeAccount
from youtube.services import build_embed_iframe, upload_video


class CrossPostPageView(View):
    """Render the unified multi-platform video upload page."""

    def get(self, request):
        return render(request, 'publish.html')


class MultiPlatformPublishView(APIView):
    """Upload one video to multiple selected social platforms (YouTube, LinkedIn)."""

    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        video_file = request.FILES.get('video')
        if not video_file:
            return Response({'detail': 'Video file is required.'}, status=status.HTTP_400_BAD_REQUEST)

        platforms = request.data.getlist('platforms') if hasattr(request.data, 'getlist') else request.data.get('platforms', [])
        if isinstance(platforms, str):
            platforms = [p.strip() for p in platforms.split(',') if p.strip()]
        if not platforms:
            return Response({'detail': 'Select at least one platform.'}, status=status.HTTP_400_BAD_REQUEST)

        title = (request.data.get('title') or '').strip()
        description = (request.data.get('description') or '').strip()
        youtube_privacy = request.data.get('youtube_privacy') or 'private'
        linkedin_visibility = request.data.get('linkedin_visibility') or 'PUBLIC'

        if 'youtube' in platforms and not title:
            return Response({'detail': 'Title is required when uploading to YouTube.'}, status=status.HTTP_400_BAD_REQUEST)

        _, ext = os.path.splitext(video_file.name)
        suffix = ext or '.mp4'
        tmp_path = None
        results = {}

        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                for chunk in video_file.chunks():
                    tmp.write(chunk)
                tmp_path = tmp.name

            if 'youtube' in platforms:
                yt_id = request.data.get('youtube_account_id')
                yt_account = (
                    YouTubeAccount.objects.filter(pk=yt_id, is_active=True).first()
                    if yt_id
                    else YouTubeAccount.objects.filter(is_active=True).first()
                )
                if not yt_account:
                    results['youtube'] = {'status': 'failed', 'error': 'No active YouTube account connected.'}
                else:
                    try:
                        yt_resp = upload_video(
                            account=yt_account,
                            file_path=tmp_path,
                            title=title[:100],
                            description=description,
                            privacy_status=youtube_privacy,
                        )
                        vid = yt_resp['id']
                        embed_code = yt_resp.get('player', {}).get('embedHtml') or build_embed_iframe(vid)
                        url = f'https://youtu.be/{vid}'
                        VideoRecord.objects.create(
                            account=yt_account,
                            youtube_video_id=vid,
                            title=title[:100],
                            description=description,
                            privacy_status=youtube_privacy,
                            youtube_url=url,
                            embed_code=embed_code,
                        )
                        results['youtube'] = {'status': 'published', 'id': vid, 'url': url}
                    except HttpError as exc:
                        results['youtube'] = {'status': 'failed', 'error': f'YouTube API error: {exc.reason}'}
                    except Exception as exc:
                        results['youtube'] = {'status': 'failed', 'error': str(exc)}

            if 'linkedin' in platforms:
                li_id = request.data.get('linkedin_account_id')
                li_account = (
                    LinkedInAccount.objects.filter(pk=li_id, is_active=True).first()
                    if li_id
                    else (
                        LinkedInAccount.objects.filter(is_active=True, account_type='organization').first()
                        or LinkedInAccount.objects.filter(is_active=True).first()
                    )
                )
                if not li_account:
                    results['linkedin'] = {'status': 'failed', 'error': 'No active LinkedIn account connected.'}
                else:
                    caption = description or title
                    try:
                        post_urn, video_urn = upload_linkedin_video(
                            account=li_account,
                            file_path=tmp_path,
                            commentary=caption,
                            visibility=linkedin_visibility,
                        )
                        post_url = f'https://www.linkedin.com/feed/update/{post_urn}/' if post_urn else ''
                        final_urn = post_urn or video_urn
                        LinkedInPost.objects.create(
                            account=li_account,
                            post_urn=final_urn,
                            video_urn=video_urn,
                            commentary=caption,
                            visibility=linkedin_visibility,
                            post_url=post_url,
                            embed_code=build_linkedin_embed_iframe(final_urn),
                        )
                        results['linkedin'] = {'status': 'published', 'id': final_urn, 'url': post_url}
                    except requests.HTTPError as exc:
                        detail = exc.response.text if exc.response is not None else str(exc)
                        results['linkedin'] = {'status': 'failed', 'error': f'LinkedIn API error: {detail}'}
                    except Exception as exc:
                        results['linkedin'] = {'status': 'failed', 'error': str(exc)}
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

        any_success = any(r.get('status') == 'published' for r in results.values())
        resp_status = status.HTTP_201_CREATED if any_success else status.HTTP_502_BAD_GATEWAY
        return Response({'results': results}, status=resp_status)

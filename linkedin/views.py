import os
import secrets
import tempfile
from datetime import timedelta

import requests
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views import View
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import LinkedInAccount, LinkedInPost
from .serializers import (
    LinkedInAccountSerializer,
    LinkedInPostSerializer,
    LinkedInPostUpdateSerializer,
    LinkedInVideoUploadSerializer,
)
from .services import (
    build_linkedin_auth_url,
    build_linkedin_embed_iframe,
    delete_linkedin_post,
    exchange_code_for_token,
    fetch_linkedin_organizations,
    fetch_linkedin_profile,
    update_linkedin_post,
    upload_linkedin_video,
)


class LinkedInUploadPageView(View):
    """Render the LinkedIn video upload and posts management page."""

    def get(self, request):
        return render(request, 'linkedin.html')


class LinkedInAccountsPageView(View):
    """Render the social accounts page."""

    def get(self, request):
        return render(request, 'social_accounts.html')


class LinkedInAuthView(APIView):
    """Start the LinkedIn OAuth 2.0 flow."""

    def get(self, request):
        state = secrets.token_urlsafe(24)
        request.session['linkedin_oauth_state'] = state
        cache.set(f'li_state_{state}', True, timeout=600)
        return redirect(build_linkedin_auth_url(state))


class LinkedInCallbackView(APIView):
    """Handle LinkedIn OAuth 2.0 callback and store account credentials."""

    def get(self, request):
        code = request.query_params.get('code')
        state = request.query_params.get('state')
        if not code:
            return Response(
                {'detail': request.query_params.get('error_description', 'Authorization failed.')},
                status=status.HTTP_400_BAD_REQUEST,
            )

        valid_state = (
            state
            and (
                state == request.session.get('linkedin_oauth_state')
                or cache.get(f'li_state_{state}')
            )
        )
        if not valid_state:
            return Response({'detail': 'Invalid OAuth state.'}, status=status.HTTP_400_BAD_REQUEST)
        cache.delete(f'li_state_{state}')

        token_data = exchange_code_for_token(code)
        access_token = token_data['access_token']
        expires_in = token_data.get('expires_in')
        expires_at = timezone.now() + timedelta(seconds=int(expires_in)) if expires_in else None

        person_urn, full_name, email, avatar_url = fetch_linkedin_profile(access_token)
        defaults = {
            'account_type': 'person',
            'full_name': full_name,
            'email': email,
            'avatar_url': avatar_url,
            'is_active': True,
            'access_token': access_token,
            'expires_at': expires_at,
        }
        if token_data.get('refresh_token'):
            defaults['refresh_token'] = token_data['refresh_token']

        LinkedInAccount.objects.update_or_create(person_urn=person_urn, defaults=defaults)

        try:
            for org_urn, org_name, org_logo in fetch_linkedin_organizations(access_token):
                org_defaults = {
                    'account_type': 'organization',
                    'full_name': org_name,
                    'email': '',
                    'avatar_url': org_logo,
                    'is_active': True,
                    'access_token': access_token,
                    'expires_at': expires_at,
                }
                if token_data.get('refresh_token'):
                    org_defaults['refresh_token'] = token_data['refresh_token']
                LinkedInAccount.objects.update_or_create(person_urn=org_urn, defaults=org_defaults)
        except requests.RequestException:
            pass

        return redirect('/social-accounts/')


class LinkedInAccountListView(APIView):
    """List active connected LinkedIn accounts."""

    def get(self, request):
        accounts = LinkedInAccount.objects.filter(is_active=True).order_by('account_type', 'full_name')
        return Response(LinkedInAccountSerializer(accounts, many=True).data)


class LinkedInAccountDetailView(APIView):
    """Soft-disconnect a LinkedIn account while preserving its post records."""

    def delete(self, request, pk):
        account = LinkedInAccount.objects.filter(pk=pk, is_active=True).first()
        if not account:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        account.is_active = False
        account.access_token = ''
        account.refresh_token = ''
        account.save(update_fields=['is_active', 'access_token', 'refresh_token', 'updated_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)


class LinkedInPostListCreateView(APIView):
    """List saved LinkedIn posts or upload a new video post."""

    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        posts = list(LinkedInPost.objects.select_related('account').filter(account__is_active=True))
        for post in posts:
            if not post.embed_code and post.post_urn:
                post.embed_code = build_linkedin_embed_iframe(post.post_urn)
                post.save(update_fields=['embed_code'])
        return Response(LinkedInPostSerializer(posts, many=True).data)

    def post(self, request):
        serializer = LinkedInVideoUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        account_id = data.get('account_id')
        if account_id:
            account = LinkedInAccount.objects.filter(pk=account_id, is_active=True).first()
        else:
            account = (
                LinkedInAccount.objects.filter(is_active=True, account_type='organization').first()
                or LinkedInAccount.objects.filter(is_active=True).first()
            )

        if not account:
            return Response(
                {'detail': 'No LinkedIn account connected. Connect an account first.'},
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

            post_urn, video_urn = upload_linkedin_video(
                account=account,
                file_path=tmp_path,
                commentary=data['commentary'],
                visibility=data['visibility'],
            )
        except requests.HTTPError as exc:
            detail = exc.response.text if exc.response is not None else str(exc)
            return Response(
                {'detail': f'LinkedIn API error: {detail}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

        post_url = f'https://www.linkedin.com/feed/update/{post_urn}/' if post_urn else ''
        final_urn = post_urn or video_urn
        record = LinkedInPost.objects.create(
            account=account,
            post_urn=final_urn,
            video_urn=video_urn,
            commentary=data['commentary'],
            visibility=data['visibility'],
            post_url=post_url,
            embed_code=build_linkedin_embed_iframe(final_urn),
        )
        return Response(LinkedInPostSerializer(record).data, status=status.HTTP_201_CREATED)


class LinkedInPostDetailView(APIView):
    """Update or delete a LinkedIn post."""

    def patch(self, request, post_urn):
        record = LinkedInPost.objects.select_related('account').filter(post_urn=post_urn).first()
        if not record:
            return Response({'detail': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = LinkedInPostUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        commentary = serializer.validated_data['commentary']

        try:
            update_linkedin_post(record.account, post_urn, commentary)
        except requests.HTTPError as exc:
            detail = exc.response.text if exc.response is not None else str(exc)
            return Response(
                {'detail': f'LinkedIn API error: {detail}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        record.commentary = commentary
        record.save(update_fields=['commentary'])
        return Response(LinkedInPostSerializer(record).data)

    def delete(self, request, post_urn):
        record = LinkedInPost.objects.select_related('account').filter(post_urn=post_urn).first()
        if not record:
            return Response({'detail': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)

        try:
            delete_linkedin_post(record.account, post_urn)
        except requests.HTTPError as exc:
            detail = exc.response.text if exc.response is not None else str(exc)
            return Response(
                {'detail': f'LinkedIn API error: {detail}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        record.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

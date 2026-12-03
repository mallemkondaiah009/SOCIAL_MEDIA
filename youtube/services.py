from django.conf import settings
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload


def build_oauth_flow(state=None):
    """Create a Google OAuth 2.0 Flow configured from Django settings."""
    client_config = {
        'web': {
            'client_id': settings.YOUTUBE_CLIENT_ID,
            'project_id': settings.YOUTUBE_PROJECT_ID,
            'auth_uri': settings.YOUTUBE_AUTH_URI,
            'token_uri': settings.YOUTUBE_TOKEN_URI,
            'client_secret': settings.YOUTUBE_CLIENT_SECRET,
            'redirect_uris': [settings.YOUTUBE_REDIRECT_URI],
        }
    }
    return Flow.from_client_config(
        client_config,
        scopes=settings.YOUTUBE_SCOPES,
        state=state,
        redirect_uri=settings.YOUTUBE_REDIRECT_URI,
    )


def get_youtube_client(account):
    """Build an authenticated YouTube Data API v3 client, refreshing tokens if needed."""
    scopes = account.scopes.split() if account.scopes else settings.YOUTUBE_SCOPES
    creds = Credentials(
        token=account.access_token,
        refresh_token=account.refresh_token or None,
        token_uri=account.token_uri,
        client_id=settings.YOUTUBE_CLIENT_ID,
        client_secret=settings.YOUTUBE_CLIENT_SECRET,
        scopes=scopes,
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        account.access_token = creds.token
        account.save(update_fields=['access_token', 'updated_at'])

    return build('youtube', 'v3', credentials=creds)


def _extract_channel_logo(snippet):
    thumbnails = snippet.get('thumbnails', {})
    for size in ('medium', 'default', 'high'):
        url = thumbnails.get(size, {}).get('url')
        if url:
            return url
    return ''


def fetch_channel_info(creds):
    """Return (channel_id, channel_title, channel_logo_url) for the authenticated YouTube account."""
    youtube = build('youtube', 'v3', credentials=creds)
    response = youtube.channels().list(part='snippet', mine=True).execute()
    items = response.get('items', [])
    if not items:
        raise ValueError('No YouTube channel found for this Google account.')
    channel = items[0]
    snippet = channel.get('snippet', {})
    return channel['id'], snippet.get('title', ''), _extract_channel_logo(snippet)


def fetch_channel_logo(account):
    """Fetch the profile logo URL for an existing YouTubeAccount."""
    youtube = get_youtube_client(account)
    response = youtube.channels().list(part='snippet', id=account.channel_id).execute()
    items = response.get('items', [])
    if not items:
        return ''
    return _extract_channel_logo(items[0].get('snippet', {}))


def fetch_channel_videos(account, max_results=25):
    """Fetch uploaded videos from a connected YouTube channel's uploads playlist."""
    youtube = get_youtube_client(account)
    ch_resp = youtube.channels().list(part='contentDetails', id=account.channel_id).execute()
    ch_items = ch_resp.get('items', [])
    if not ch_items:
        return []

    uploads_playlist_id = (
        ch_items[0]
        .get('contentDetails', {})
        .get('relatedPlaylists', {})
        .get('uploads')
    )
    if not uploads_playlist_id:
        return []

    pl_resp = youtube.playlistItems().list(
        part='contentDetails',
        playlistId=uploads_playlist_id,
        maxResults=max_results,
    ).execute()
    video_ids = [
        item['contentDetails']['videoId']
        for item in pl_resp.get('items', [])
        if item.get('contentDetails', {}).get('videoId')
    ]
    if not video_ids:
        return []

    vids_resp = youtube.videos().list(
        part='snippet,status,player',
        id=','.join(video_ids),
    ).execute()

    results = []
    for item in vids_resp.get('items', []):
        vid = item['id']
        snippet = item.get('snippet', {})
        status_info = item.get('status', {})
        player = item.get('player', {})
        results.append({
            'youtube_video_id': vid,
            'title': snippet.get('title', 'Untitled')[:100],
            'description': snippet.get('description', ''),
            'privacy_status': status_info.get('privacyStatus', 'private'),
            'youtube_url': f'https://youtu.be/{vid}',
            'embed_code': player.get('embedHtml') or build_embed_iframe(vid),
        })
    return results


def upload_video(account, file_path, title, description='', privacy_status='private'):
    """Upload a video file to YouTube using a resumable upload and return the API response."""
    youtube = get_youtube_client(account)
    body = {
        'snippet': {
            'title': title,
            'description': description,
            'categoryId': '22',
        },
        'status': {
            'privacyStatus': privacy_status,
            'embeddable': True,
        },
    }
    media = MediaFileUpload(file_path, chunksize=5 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part='snippet,status,player', body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()
    return response


def build_embed_iframe(youtube_video_id):
    """Build standard YouTube iframe embed HTML for a video ID."""
    return (
        f'<iframe width="560" height="315" '
        f'src="https://www.youtube.com/embed/{youtube_video_id}" '
        f'title="YouTube video player" frameborder="0" '
        f'allow="accelerometer; autoplay; clipboard-write; encrypted-media; '
        f'gyroscope; picture-in-picture; web-share" '
        f'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>'
    )


def delete_video(account, youtube_video_id):
    """Delete a video from YouTube by its video ID."""
    youtube = get_youtube_client(account)
    youtube.videos().delete(id=youtube_video_id).execute()


def update_video(account, youtube_video_id, title, description='', privacy_status='private'):
    """Update a video's title, description, and privacy status on YouTube."""
    youtube = get_youtube_client(account)
    existing = youtube.videos().list(part='snippet', id=youtube_video_id).execute()
    items = existing.get('items', [])
    category_id = items[0]['snippet'].get('categoryId', '22') if items else '22'

    body = {
        'id': youtube_video_id,
        'snippet': {
            'title': title,
            'description': description,
            'categoryId': category_id,
        },
        'status': {
            'privacyStatus': privacy_status,
            'embeddable': True,
        },
    }
    return youtube.videos().update(part='snippet,status', body=body).execute()


def fetch_video_statistics(account, video_ids):
    """Fetch view, like, and comment counts for a list of YouTube video IDs."""
    if not video_ids:
        return {}
    youtube = get_youtube_client(account)
    response = youtube.videos().list(part='statistics', id=','.join(video_ids)).execute()
    stats_map = {}
    for item in response.get('items', []):
        stats = item.get('statistics', {})
        stats_map[item['id']] = {
            'view_count': int(stats.get('viewCount', 0)),
            'like_count': int(stats.get('likeCount', 0)),
            'comment_count': int(stats.get('commentCount', 0)),
        }
    return stats_map


def _serialize_comment(snippet, comment_id):
    return {
        'id': comment_id,
        'author': snippet.get('authorDisplayName', 'Unknown'),
        'author_avatar': snippet.get('authorProfileImageUrl', ''),
        'text': snippet.get('textDisplay', snippet.get('textOriginal', '')),
        'like_count': int(snippet.get('likeCount', 0)),
        'published_at': snippet.get('publishedAt', ''),
    }


def fetch_video_comments(account, youtube_video_id):
    """Fetch top-level comments and replies for a YouTube video."""
    youtube = get_youtube_client(account)
    try:
        response = youtube.commentThreads().list(
            part='snippet,replies',
            videoId=youtube_video_id,
            maxResults=50,
            order='relevance',
            textFormat='plainText',
        ).execute()
    except HttpError as exc:
        if exc.resp.status == 403 and 'commentsDisabled' in str(exc):
            return {'comments': [], 'disabled': True}
        raise

    comments = []
    for item in response.get('items', []):
        top = item['snippet']['topLevelComment']
        entry = _serialize_comment(top['snippet'], top['id'])
        raw_replies = item.get('replies', {}).get('comments', [])
        total_replies = int(item['snippet'].get('totalReplyCount', 0))
        if total_replies > len(raw_replies):
            replies_resp = youtube.comments().list(
                part='snippet',
                parentId=top['id'],
                maxResults=100,
                textFormat='plainText',
            ).execute()
            raw_replies = replies_resp.get('items', [])
        entry['replies'] = [
            _serialize_comment(reply['snippet'], reply['id'])
            for reply in raw_replies
        ]
        comments.append(entry)

    return {'comments': comments, 'disabled': False}


def update_video_comment(account, comment_id, text):
    """Update the text of an existing YouTube comment or reply."""
    youtube = get_youtube_client(account)
    response = youtube.comments().update(
        part='snippet',
        body={
            'id': comment_id,
            'snippet': {'textOriginal': text},
        },
    ).execute()
    return _serialize_comment(response['snippet'], response['id'])


def delete_video_comment(account, comment_id):
    """Delete a comment authored by the channel, or reject another user's comment on an owned video."""
    youtube = get_youtube_client(account)
    try:
        youtube.comments().delete(id=comment_id).execute()
    except HttpError:
        # YouTube only allows comments.delete() for your own comments;
        # channel owners remove other users' comments via setModerationStatus('rejected').
        youtube.comments().setModerationStatus(
            id=comment_id,
            moderationStatus='rejected',
        ).execute()


def post_video_comment(account, youtube_video_id, text, parent_id=None):
    """Post a top-level comment or reply on a YouTube video."""
    youtube = get_youtube_client(account)
    if parent_id:
        response = youtube.comments().insert(
            part='snippet',
            body={
                'snippet': {
                    'parentId': parent_id,
                    'textOriginal': text,
                }
            },
        ).execute()
        return _serialize_comment(response['snippet'], response['id'])

    response = youtube.commentThreads().insert(
        part='snippet',
        body={
            'snippet': {
                'videoId': youtube_video_id,
                'topLevelComment': {
                    'snippet': {'textOriginal': text},
                },
            }
        },
    ).execute()
    top = response['snippet']['topLevelComment']
    return _serialize_comment(top['snippet'], top['id'])

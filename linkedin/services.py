import os
import urllib.parse

import requests
from django.conf import settings


def _rest_headers(access_token):
    return {
        'Authorization': f'Bearer {access_token}',
        'LinkedIn-Version': settings.LINKEDIN_API_VERSION,
        'X-Restli-Protocol-Version': '2.0.0',
    }


def build_linkedin_auth_url(state):
    """Build the LinkedIn OAuth 2.0 authorization URL."""
    params = {
        'response_type': 'code',
        'client_id': settings.LINKEDIN_CLIENT_ID,
        'redirect_uri': settings.LINKEDIN_REDIRECT_URI,
        'state': state,
        'scope': ' '.join(settings.LINKEDIN_SCOPES),
    }
    return f'https://www.linkedin.com/oauth/v2/authorization?{urllib.parse.urlencode(params)}'


def exchange_code_for_token(code):
    """Exchange an authorization code for LinkedIn OAuth tokens."""
    response = requests.post(
        'https://www.linkedin.com/oauth/v2/accessToken',
        data={
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': settings.LINKEDIN_REDIRECT_URI,
            'client_id': settings.LINKEDIN_CLIENT_ID,
            'client_secret': settings.LINKEDIN_CLIENT_SECRET,
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def fetch_linkedin_profile(access_token):
    """Fetch OpenID userinfo and return (person_urn, full_name, email, avatar_url)."""
    response = requests.get(
        'https://api.linkedin.com/v2/userinfo',
        headers={'Authorization': f'Bearer {access_token}'},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()
    sub = data['sub']
    person_urn = sub if sub.startswith('urn:li:') else f'urn:li:person:{sub}'
    return (
        person_urn,
        data.get('name', ''),
        data.get('email', ''),
        data.get('picture', ''),
    )


def fetch_linkedin_organizations(access_token):
    """Fetch LinkedIn Company Pages where the user is an approved administrator."""
    headers = _rest_headers(access_token)
    resp = requests.get(
        'https://api.linkedin.com/rest/organizationAcls?q=roleAssignee&role=ADMINISTRATOR&state=APPROVED',
        headers=headers,
        timeout=30,
    )
    resp.raise_for_status()
    elements = resp.json().get('elements', [])

    orgs = []
    seen = set()
    for elem in elements:
        org_urn = elem.get('organization') or ''
        if not org_urn or org_urn in seen:
            continue
        seen.add(org_urn)
        org_id = org_urn.split(':')[-1]
        org_name = f'LinkedIn Page ({org_id})'
        logo_url = ''
        try:
            org_resp = requests.get(
                f'https://api.linkedin.com/rest/organizations/{org_id}',
                headers=headers,
                timeout=30,
            )
            if org_resp.ok:
                org_data = org_resp.json()
                org_name = org_data.get('localizedName') or org_name
        except requests.RequestException:
            pass
        orgs.append((org_urn, org_name, logo_url))
    return orgs


def upload_linkedin_video(account, file_path, commentary='', visibility='PUBLIC'):
    """Upload a video to LinkedIn in 3 steps (init -> PUT chunks -> finalize -> create post)."""
    headers = _rest_headers(account.access_token)
    file_size = os.path.getsize(file_path)

    # 1. Initialize video upload
    init_resp = requests.post(
        'https://api.linkedin.com/rest/videos?action=initializeUpload',
        headers={**headers, 'Content-Type': 'application/json'},
        json={
            'initializeUploadRequest': {
                'owner': account.person_urn,
                'fileSizeBytes': file_size,
                'uploadCaptions': False,
                'uploadThumbnail': False,
            }
        },
        timeout=30,
    )
    init_resp.raise_for_status()
    init_value = init_resp.json()['value']
    video_urn = init_value['video']
    upload_token = init_value.get('uploadToken', '')
    upload_instructions = init_value['uploadInstructions']

    # 2. Upload each byte range via PUT
    etags = []
    with open(file_path, 'rb') as fp:
        for part in upload_instructions:
            first_byte = part['firstByte']
            last_byte = part['lastByte']
            fp.seek(first_byte)
            chunk = fp.read(last_byte - first_byte + 1)
            put_resp = requests.put(
                part['uploadUrl'],
                data=chunk,
                headers={'Content-Type': 'application/octet-stream'},
                timeout=120,
            )
            put_resp.raise_for_status()
            etag = put_resp.headers.get('ETag') or put_resp.headers.get('etag') or ''
            if etag:
                etags.append(etag)

    # 3. Finalize video upload
    finalize_resp = requests.post(
        'https://api.linkedin.com/rest/videos?action=finalizeUpload',
        headers={**headers, 'Content-Type': 'application/json'},
        json={
            'finalizeUploadRequest': {
                'video': video_urn,
                'uploadToken': upload_token,
                'uploadedPartIds': etags,
            }
        },
        timeout=30,
    )
    finalize_resp.raise_for_status()

    # 4. Create the LinkedIn post referencing the uploaded video URN
    post_resp = requests.post(
        'https://api.linkedin.com/rest/posts',
        headers={**headers, 'Content-Type': 'application/json'},
        json={
            'author': account.person_urn,
            'commentary': commentary,
            'visibility': visibility,
            'distribution': {
                'feedDistribution': 'MAIN_FEED',
                'targetEntities': [],
                'thirdPartyDistributionChannels': [],
            },
            'content': {
                'media': {
                    'title': (commentary[:100] if commentary else 'Video Post'),
                    'id': video_urn,
                }
            },
            'lifecycleState': 'PUBLISHED',
            'isReshareDisabledByAuthor': False,
        },
        timeout=30,
    )
    post_resp.raise_for_status()
    post_urn = post_resp.headers.get('x-restli-id') or post_resp.headers.get('X-RestLi-Id') or ''
    return post_urn, video_urn


def build_linkedin_embed_iframe(post_urn):
    """Build standard LinkedIn iframe embed HTML for a post URN."""
    if not post_urn:
        return ''
    return (
        f'<iframe src="https://www.linkedin.com/embed/feed/update/{post_urn}?collapsed=1" '
        f'height="532" width="504" frameborder="0" allowfullscreen="" title="Embedded post"></iframe>'
    )


def update_linkedin_post(account, post_urn, commentary):
    """Update the commentary text of an existing LinkedIn post."""
    encoded_urn = urllib.parse.quote(post_urn, safe='')
    response = requests.patch(
        f'https://api.linkedin.com/rest/posts/{encoded_urn}',
        headers={**_rest_headers(account.access_token), 'Content-Type': 'application/json'},
        json={'patch': {'$set': {'commentary': commentary}}},
        timeout=30,
    )
    response.raise_for_status()


def delete_linkedin_post(account, post_urn):
    """Delete a LinkedIn post by its URN."""
    encoded_urn = urllib.parse.quote(post_urn, safe='')
    response = requests.delete(
        f'https://api.linkedin.com/rest/posts/{encoded_urn}',
        headers=_rest_headers(account.access_token),
        timeout=30,
    )
    response.raise_for_status()

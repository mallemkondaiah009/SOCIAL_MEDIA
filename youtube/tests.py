from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from .models import VideoRecord, YouTubeAccount


class YouTubeApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.account = YouTubeAccount.objects.create(
            channel_id='UC_TEST_123',
            channel_title='Test Channel',
            access_token='fake-access-token',
            refresh_token='fake-refresh-token',
        )

    def test_list_accounts(self):
        response = self.client.get('/api/youtube/accounts/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['channel_id'], 'UC_TEST_123')

    @patch('youtube.views.upload_video')
    def test_upload_video_success(self, mock_upload):
        mock_upload.return_value = {'id': 'yt_vid_999'}
        video = SimpleUploadedFile('clip.mp4', b'fake-video-bytes', content_type='video/mp4')

        response = self.client.post(
            '/api/youtube/videos/',
            {
                'video': video,
                'title': 'My Test Video',
                'description': 'Hello YouTube',
                'privacy_status': 'private',
                'account_id': self.account.id,
            },
            format='multipart',
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['youtube_video_id'], 'yt_vid_999')
        self.assertTrue(VideoRecord.objects.filter(youtube_video_id='yt_vid_999').exists())

    @patch('youtube.views.delete_video')
    def test_delete_video_success(self, mock_delete):
        VideoRecord.objects.create(
            account=self.account,
            youtube_video_id='yt_del_111',
            title='To Delete',
            privacy_status='private',
            youtube_url='https://youtu.be/yt_del_111',
        )

        response = self.client.delete('/api/youtube/videos/yt_del_111/')
        self.assertEqual(response.status_code, 204)
        mock_delete.assert_called_once_with(self.account, 'yt_del_111')
        self.assertFalse(VideoRecord.objects.filter(youtube_video_id='yt_del_111').exists())

    @patch('youtube.views.update_video')
    def test_update_video_success(self, mock_update):
        VideoRecord.objects.create(
            account=self.account,
            youtube_video_id='yt_edit_222',
            title='Original Title',
            description='Original Desc',
            privacy_status='private',
            youtube_url='https://youtu.be/yt_edit_222',
        )

        response = self.client.patch(
            '/api/youtube/videos/yt_edit_222/',
            {
                'title': 'Updated Title',
                'description': 'Updated Desc',
                'privacy_status': 'unlisted',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        mock_update.assert_called_once_with(
            account=self.account,
            youtube_video_id='yt_edit_222',
            title='Updated Title',
            description='Updated Desc',
            privacy_status='unlisted',
        )
        record = VideoRecord.objects.get(youtube_video_id='yt_edit_222')
        self.assertEqual(record.title, 'Updated Title')
        self.assertEqual(record.privacy_status, 'unlisted')

    @patch('youtube.views.fetch_video_statistics')
    def test_list_videos_includes_stats(self, mock_stats):
        VideoRecord.objects.create(
            account=self.account,
            youtube_video_id='yt_stat_333',
            title='Stats Video',
            privacy_status='private',
            youtube_url='https://youtu.be/yt_stat_333',
        )
        mock_stats.return_value = {
            'yt_stat_333': {'view_count': 42, 'like_count': 7, 'comment_count': 2}
        }

        response = self.client.get('/api/youtube/videos/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]['view_count'], 42)
        self.assertEqual(response.data[0]['like_count'], 7)
        self.assertEqual(response.data[0]['comment_count'], 2)

    @patch('youtube.views.fetch_video_comments')
    def test_get_video_comments(self, mock_comments):
        VideoRecord.objects.create(
            account=self.account,
            youtube_video_id='yt_cmt_444',
            title='Comments Video',
            privacy_status='private',
            youtube_url='https://youtu.be/yt_cmt_444',
        )
        mock_comments.return_value = {
            'comments': [{'id': 'c1', 'author': 'Alice', 'text': 'Nice!', 'like_count': 3, 'replies': []}],
            'disabled': False,
        }

        response = self.client.get('/api/youtube/videos/yt_cmt_444/comments/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['comments']), 1)
        self.assertEqual(response.data['comments'][0]['author'], 'Alice')

    @patch('youtube.views.post_video_comment')
    def test_post_video_comment(self, mock_post_comment):
        VideoRecord.objects.create(
            account=self.account,
            youtube_video_id='yt_cmt_555',
            title='Post Comment Video',
            privacy_status='private',
            youtube_url='https://youtu.be/yt_cmt_555',
        )
        mock_post_comment.return_value = {
            'id': 'c_new',
            'author': 'Test Channel',
            'text': 'Thanks!',
            'like_count': 0,
        }

        response = self.client.post(
            '/api/youtube/videos/yt_cmt_555/comments/',
            {'text': 'Thanks!'},
            format='json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['id'], 'c_new')

    @patch('youtube.views.update_video_comment')
    def test_update_video_comment(self, mock_update_comment):
        VideoRecord.objects.create(
            account=self.account,
            youtube_video_id='yt_cmt_666',
            title='Edit Comment Video',
            privacy_status='private',
            youtube_url='https://youtu.be/yt_cmt_666',
        )
        mock_update_comment.return_value = {
            'id': 'c1',
            'author': 'Test Channel',
            'text': 'Edited text',
            'like_count': 0,
        }

        response = self.client.patch(
            '/api/youtube/videos/yt_cmt_666/comments/c1/',
            {'text': 'Edited text'},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['text'], 'Edited text')

    @patch('youtube.views.delete_video_comment')
    def test_delete_video_comment(self, mock_delete_comment):
        VideoRecord.objects.create(
            account=self.account,
            youtube_video_id='yt_cmt_777',
            title='Delete Comment Video',
            privacy_status='private',
            youtube_url='https://youtu.be/yt_cmt_777',
        )

        response = self.client.delete('/api/youtube/videos/yt_cmt_777/comments/c1/')
        self.assertEqual(response.status_code, 204)
        mock_delete_comment.assert_called_once_with(self.account, 'c1')

    @patch('youtube.views.fetch_video_statistics')
    @patch('youtube.views.fetch_channel_videos')
    def test_sync_channel_videos_when_empty(self, mock_fetch_videos, mock_stats):
        mock_fetch_videos.return_value = [
            {
                'youtube_video_id': 'yt_sync_888',
                'title': 'Synced Video',
                'description': 'From YouTube',
                'privacy_status': 'public',
                'youtube_url': 'https://youtu.be/yt_sync_888',
                'embed_code': '<iframe src="https://www.youtube.com/embed/yt_sync_888"></iframe>',
            }
        ]
        mock_stats.return_value = {
            'yt_sync_888': {'view_count': 10, 'like_count': 2, 'comment_count': 1}
        }

        response = self.client.get('/api/youtube/videos/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['youtube_video_id'], 'yt_sync_888')
        self.assertTrue(VideoRecord.objects.filter(youtube_video_id='yt_sync_888').exists())

    def test_disconnect_account_marks_inactive_and_preserves_videos(self):
        VideoRecord.objects.create(
            account=self.account,
            youtube_video_id='yt_keep_999',
            title='Keep Me',
            privacy_status='private',
            youtube_url='https://youtu.be/yt_keep_999',
        )

        response = self.client.delete(f'/api/youtube/accounts/{self.account.id}/')
        self.assertEqual(response.status_code, 204)

        self.account.refresh_from_db()
        self.assertFalse(self.account.is_active)
        self.assertEqual(self.account.access_token, '')
        self.assertTrue(VideoRecord.objects.filter(youtube_video_id='yt_keep_999').exists())

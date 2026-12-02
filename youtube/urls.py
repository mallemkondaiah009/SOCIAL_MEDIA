from django.urls import path

from .views import (
    VideoCommentDetailView,
    VideoCommentsView,
    VideoDetailView,
    VideoListCreateView,
    VideoUploadPageView,
    YouTubeAccountDetailView,
    YouTubeAccountListView,
    YouTubeAccountsPageView,
    YouTubeAuthView,
    YouTubeCallbackView,
)

urlpatterns = [
    path('youtube/', VideoUploadPageView.as_view(), name='youtube-video-upload-page'),
    path('youtube-accounts/', YouTubeAccountsPageView.as_view(), name='youtube-accounts-page'),
    path('api/youtube/auth/', YouTubeAuthView.as_view(), name='youtube-auth'),
    path('api/youtube/callback/', YouTubeCallbackView.as_view(), name='youtube-callback'),
    path('api/youtube/accounts/', YouTubeAccountListView.as_view(), name='youtube-accounts'),
    path('api/youtube/accounts/<int:pk>/', YouTubeAccountDetailView.as_view(), name='youtube-account-detail'),
    path('api/youtube/videos/', VideoListCreateView.as_view(), name='youtube-videos'),
    path('api/youtube/videos/<str:youtube_video_id>/', VideoDetailView.as_view(), name='youtube-video-detail'),
    path('api/youtube/videos/<str:youtube_video_id>/comments/', VideoCommentsView.as_view(), name='youtube-video-comments'),
    path('api/youtube/videos/<str:youtube_video_id>/comments/<str:comment_id>/', VideoCommentDetailView.as_view(), name='youtube-video-comment-detail'),
]

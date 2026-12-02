from django.urls import path

from .views import (
    LinkedInAccountDetailView,
    LinkedInAccountListView,
    LinkedInAccountsPageView,
    LinkedInAuthView,
    LinkedInCallbackView,
    LinkedInPostDetailView,
    LinkedInPostListCreateView,
    LinkedInUploadPageView,
)

urlpatterns = [
    path('linkedin/', LinkedInUploadPageView.as_view(), name='linkedin-video-upload-page'),
    path('linkedin-accounts/', LinkedInAccountsPageView.as_view(), name='linkedin-accounts-page'),
    path('api/linkedin/auth/', LinkedInAuthView.as_view(), name='linkedin-auth'),
    path('api/linkedin/callback/', LinkedInCallbackView.as_view(), name='linkedin-callback'),
    path('api/linkedin/accounts/', LinkedInAccountListView.as_view(), name='linkedin-accounts'),
    path('api/linkedin/accounts/<int:pk>/', LinkedInAccountDetailView.as_view(), name='linkedin-account-detail'),
    path('api/linkedin/posts/', LinkedInPostListCreateView.as_view(), name='linkedin-posts'),
    path('api/linkedin/posts/<path:post_urn>/', LinkedInPostDetailView.as_view(), name='linkedin-post-detail'),
]

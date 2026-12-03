from django.urls import path

from .views import CrossPostPageView, MultiPlatformPublishView

urlpatterns = [
    path('publish/', CrossPostPageView.as_view(), name='publish-page'),
    path('api/publish/', MultiPlatformPublishView.as_view(), name='multi-platform-publish'),
]

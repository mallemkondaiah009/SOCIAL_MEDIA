from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

from .publish import MultiPlatformPublishView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', TemplateView.as_view(template_name='home.html'), name='home'),
    path('publish/', TemplateView.as_view(template_name='publish.html'), name='publish-page'),
    path('api/publish/', MultiPlatformPublishView.as_view(), name='multi-platform-publish'),
    path('youtube-hub/', TemplateView.as_view(template_name='youtube.html'), name='youtube-hub'),
    path('linkedin-hub/', TemplateView.as_view(template_name='linkedin.html'), name='linkedin-hub'),
    path('social-accounts/', TemplateView.as_view(template_name='social_accounts.html'), name='social-accounts'),
    path('', include('youtube.urls')),
    path('', include('linkedin.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

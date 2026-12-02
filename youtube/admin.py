from django.contrib import admin
from django.utils.html import format_html

from .models import VideoRecord, YouTubeAccount


@admin.register(YouTubeAccount)
class YouTubeAccountAdmin(admin.ModelAdmin):
    list_display = ('channel_title', 'channel_id', 'is_active', 'has_refresh_token', 'updated_at')
    list_filter = ('is_active',)
    search_fields = ('channel_title', 'channel_id')
    readonly_fields = ('channel_id', 'updated_at')
    ordering = ('-updated_at',)

    @admin.display(boolean=True, description='Refresh Token')
    def has_refresh_token(self, obj):
        return bool(obj.refresh_token)


@admin.register(VideoRecord)
class VideoRecordAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'youtube_video_id',
        'account',
        'privacy_status',
        'youtube_link',
        'created_at',
    )
    list_filter = ('privacy_status', 'account', 'created_at')
    search_fields = ('title', 'youtube_video_id', 'description')
    readonly_fields = ('youtube_video_id', 'youtube_url', 'created_at')
    ordering = ('-created_at',)

    @admin.display(description='YouTube')
    def youtube_link(self, obj):
        if not obj.youtube_url:
            return '-'
        return format_html(
            '<a href="{}" target="_blank" rel="noopener">Watch</a>',
            obj.youtube_url,
        )

from django.db import models


class YouTubeAccount(models.Model):
    """Stores OAuth 2.0 credentials for a connected YouTube channel."""

    channel_id = models.CharField(max_length=128, unique=True)
    channel_title = models.CharField(max_length=255, blank=True, default='')
    channel_logo_url = models.URLField(blank=True, default='')
    is_active = models.BooleanField(default=True)
    access_token = models.TextField(blank=True, default='')
    refresh_token = models.TextField(blank=True, default='')
    token_uri = models.CharField(max_length=255, default='https://oauth2.googleapis.com/token')
    scopes = models.TextField(blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.channel_title or self.channel_id}'


class VideoRecord(models.Model):
    """Tracks videos uploaded to YouTube through this app."""

    PRIVACY_CHOICES = [
        ('private', 'Private'),
        ('unlisted', 'Unlisted'),
        ('public', 'Public'),
    ]

    account = models.ForeignKey(YouTubeAccount, on_delete=models.CASCADE, related_name='videos')
    youtube_video_id = models.CharField(max_length=64, unique=True)
    title = models.CharField(max_length=100)
    description = models.TextField(blank=True, default='')
    privacy_status = models.CharField(max_length=16, choices=PRIVACY_CHOICES, default='private')
    youtube_url = models.URLField()
    embed_code = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.title} ({self.youtube_video_id})'

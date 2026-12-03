from django.db import models


class LinkedInAccount(models.Model):
    """Stores OAuth 2.0 credentials for a connected LinkedIn profile or Company Page."""

    ACCOUNT_TYPE_CHOICES = [
        ('person', 'Personal Profile'),
        ('organization', 'Company Page'),
    ]

    person_urn = models.CharField(max_length=128, unique=True)
    account_type = models.CharField(max_length=20, choices=ACCOUNT_TYPE_CHOICES, default='person')
    full_name = models.CharField(max_length=255, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    avatar_url = models.URLField(blank=True, default='')
    is_active = models.BooleanField(default=True)
    access_token = models.TextField(blank=True, default='')
    refresh_token = models.TextField(blank=True, default='')
    expires_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.full_name or self.person_urn


class LinkedInPost(models.Model):
    """Tracks video posts published to LinkedIn through this app."""

    VISIBILITY_CHOICES = [
        ('PUBLIC', 'Public'),
        ('CONNECTIONS', 'Connections Only'),
    ]

    account = models.ForeignKey(
        LinkedInAccount,
        on_delete=models.CASCADE,
        related_name='posts',
    )
    post_urn = models.CharField(max_length=128, unique=True)
    video_urn = models.CharField(max_length=128, blank=True, default='')
    commentary = models.TextField(blank=True, default='')
    visibility = models.CharField(max_length=20, choices=VISIBILITY_CHOICES, default='PUBLIC')
    post_url = models.URLField(blank=True, default='')
    embed_code = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.commentary[:40] or self.post_urn}'

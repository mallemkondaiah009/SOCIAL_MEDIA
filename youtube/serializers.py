from rest_framework import serializers

from .models import VideoRecord, YouTubeAccount


class YouTubeAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = YouTubeAccount
        fields = ['id', 'channel_id', 'channel_title', 'channel_logo_url', 'is_active', 'updated_at']


class VideoRecordSerializer(serializers.ModelSerializer):
    channel_title = serializers.CharField(source='account.channel_title', read_only=True)

    class Meta:
        model = VideoRecord
        fields = [
            'id',
            'youtube_video_id',
            'title',
            'description',
            'privacy_status',
            'youtube_url',
            'embed_code',
            'channel_title',
            'created_at',
        ]


class VideoUploadSerializer(serializers.Serializer):
    video = serializers.FileField()
    title = serializers.CharField(max_length=100)
    description = serializers.CharField(required=False, allow_blank=True, default='')
    privacy_status = serializers.ChoiceField(
        choices=['private', 'unlisted', 'public'],
        default='private',
    )
    account_id = serializers.IntegerField(required=False)


class VideoUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=100)
    description = serializers.CharField(required=False, allow_blank=True, default='')
    privacy_status = serializers.ChoiceField(
        choices=['private', 'unlisted', 'public'],
    )

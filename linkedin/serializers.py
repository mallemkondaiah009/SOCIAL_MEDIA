from rest_framework import serializers

from .models import LinkedInAccount, LinkedInPost


class LinkedInAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = LinkedInAccount
        fields = [
            'id',
            'person_urn',
            'account_type',
            'full_name',
            'email',
            'avatar_url',
            'is_active',
            'updated_at',
        ]


class LinkedInPostSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source='account.full_name', read_only=True)

    class Meta:
        model = LinkedInPost
        fields = [
            'id',
            'post_urn',
            'video_urn',
            'commentary',
            'visibility',
            'post_url',
            'embed_code',
            'author_name',
            'created_at',
        ]


class LinkedInVideoUploadSerializer(serializers.Serializer):
    video = serializers.FileField()
    commentary = serializers.CharField(required=False, allow_blank=True, default='')
    visibility = serializers.ChoiceField(
        choices=['PUBLIC', 'CONNECTIONS'],
        default='PUBLIC',
    )
    account_id = serializers.IntegerField(required=False)


class LinkedInPostUpdateSerializer(serializers.Serializer):
    commentary = serializers.CharField(allow_blank=True)

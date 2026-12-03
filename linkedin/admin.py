from django.contrib import admin
from django.utils.html import format_html

from .models import LinkedInAccount, LinkedInPost


@admin.register(LinkedInAccount)
class LinkedInAccountAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'account_type', 'person_urn', 'email', 'is_active', 'updated_at')
    list_filter = ('account_type', 'is_active')
    search_fields = ('full_name', 'person_urn', 'email')
    readonly_fields = ('person_urn', 'updated_at')
    ordering = ('-updated_at',)


@admin.register(LinkedInPost)
class LinkedInPostAdmin(admin.ModelAdmin):
    list_display = ('post_urn', 'account', 'visibility', 'post_link', 'created_at')
    list_filter = ('visibility', 'account', 'created_at')
    search_fields = ('post_urn', 'video_urn', 'commentary')
    readonly_fields = ('post_urn', 'video_urn', 'post_url', 'created_at')
    ordering = ('-created_at',)

    @admin.display(description='LinkedIn')
    def post_link(self, obj):
        if not obj.post_url:
            return '-'
        return format_html(
            '<a href="{}" target="_blank" rel="noopener">View</a>',
            obj.post_url,
        )

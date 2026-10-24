from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ["title", "audience", "user", "created_at", "is_active"]
    list_filter = ["audience", "is_active"]
    search_fields = ["title", "body", "user__username"]
    autocomplete_fields = ["user"]
    fields = ["title", "body", "audience", "user", "link", "is_active"]

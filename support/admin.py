from django.contrib import admin

from .models import SupportMessage


@admin.register(SupportMessage)
class SupportMessageAdmin(admin.ModelAdmin):
    list_display = ["who", "sender", "short_body", "created_at", "read_by_user"]
    list_filter = ["sender", "read_by_user"]
    search_fields = ["user__username", "user__email", "guest_name", "guest_email", "body"]
    autocomplete_fields = ["user"]

    @admin.display(description="From")
    def who(self, obj):
        if obj.user_id:
            return obj.user.username
        if obj.guest_name:
            return f"{obj.guest_name} (guest)"
        return "—"

    @admin.display(description="Message")
    def short_body(self, obj):
        return obj.body[:60]

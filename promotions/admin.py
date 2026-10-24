from django.contrib import admin
from django.utils import timezone

from notifications.models import Audience, Notification

from .models import PromoAudience, PromoCode, Redemption


@admin.register(PromoCode)
class PromoCodeAdmin(admin.ModelAdmin):
    list_display = ["code", "label_display", "audience", "user", "expires_at", "redeemed", "max_redemptions", "is_active"]
    list_filter = ["discount_type", "audience", "is_active"]
    search_fields = ["code", "description", "user__username"]
    autocomplete_fields = ["user"]
    fields = [
        "code", "description", "discount_type", "value", "expires_at", "max_redemptions",
        "audience", "user", "send_notification", "is_active",
    ]
    actions = ["send_as_notification"]

    @admin.display(description="Discount")
    def label_display(self, obj):
        return obj.label

    @admin.display(description="Redeemed")
    def redeemed(self, obj):
        return obj.redemptions.count()

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # A new code is announced once, if the box is ticked.
        if obj.send_notification and not obj.notified_at:
            self._notify(obj)

    @staticmethod
    def _notify(obj):
        Notification.objects.create(
            title="You have a discount code",
            body=f"Use code {obj.code} on your next job - {obj.label}. Redeem it before "
            f"{obj.expires_at:%d %b %Y}.",
            code=obj.code,
            audience=Audience.USER if obj.audience == PromoAudience.USER else Audience.OWNERS,
            user=obj.user if obj.audience == PromoAudience.USER else None,
        )
        PromoCode.objects.filter(pk=obj.pk).update(notified_at=timezone.now())

    @admin.action(description="Send selected codes to their owners as a notification (again)")
    def send_as_notification(self, request, queryset):
        for promo in queryset:
            self._notify(promo)
        self.message_user(request, f"Sent {queryset.count()} notification(s).")


@admin.register(Redemption)
class RedemptionAdmin(admin.ModelAdmin):
    list_display = ["promo", "owner", "status_display", "discount_applied", "used_at", "created_at"]
    list_filter = ["promo"]
    search_fields = ["promo__code", "owner__username"]

    @admin.display(description="Status")
    def status_display(self, obj):
        return obj.status

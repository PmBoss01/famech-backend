from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.utils import timezone

from mechanics.models import MechanicProfile
from mechanics.services import sync_verified_starting_rating

from .emails import send_verification_reviewed_email
from .models import CustomUser, IdentityVerification, VerificationStatus


@admin.register(CustomUser)
class UserAdmin(DjangoUserAdmin):
    list_display = ["username", "email", "role", "phone_number", "is_staff"]
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("FAMECH", {"fields": ("role", "phone_number")}),
    )


@admin.register(IdentityVerification)
class IdentityVerificationAdmin(admin.ModelAdmin):
    list_display = ["user", "status", "created_at", "reviewed_at"]
    list_filter = ["status"]
    search_fields = ["user__username", "user__email"]

    def save_model(self, request, obj, form, change):
        # Compare against what's actually in the DB, not the submitted form
        # data, so this only fires on a genuine status change — not every
        # time an admin resaves an already-decided row.
        previous_status = (
            IdentityVerification.objects.filter(pk=obj.pk).values_list("status", flat=True).first()
            if change
            else None
        )
        decided = obj.status in (VerificationStatus.APPROVED, VerificationStatus.REJECTED)
        if decided and not obj.reviewed_at:
            obj.reviewed_at = timezone.now()

        super().save_model(request, obj, form, change)

        # Providers reuse this same identity check — their public "verified"
        # flag (what nearby search filters on) follows the review outcome.
        approved = obj.status == VerificationStatus.APPROVED
        MechanicProfile.objects.filter(user=obj.user).update(is_verified=approved)
        if obj.user.role == "mechanic":
            sync_verified_starting_rating(obj.user, approved)

        if decided and previous_status != obj.status:
            send_verification_reviewed_email(
                obj.user, approved=obj.status == VerificationStatus.APPROVED, rejection_reason=obj.rejection_reason
            )

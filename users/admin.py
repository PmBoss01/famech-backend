from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import CustomUser, IdentityVerification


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

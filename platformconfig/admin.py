from django import forms
from django.contrib import admin
from django.http import HttpResponseRedirect
from django.urls import reverse

from notifications.models import Audience, Notification

from .models import CommissionRateChange, PlatformSettings


class PlatformSettingsForm(forms.ModelForm):
    notify_users = forms.BooleanField(
        required=False,
        initial=True,
        label="Tell everyone about a commission change",
        help_text="If you change the commission, send all car owners and service providers a notification "
        "saying the fee went up or down. Untick to change it quietly.",
    )

    class Meta:
        model = PlatformSettings
        fields = ["commission_percent", "commission_owed_limit"]


def _fmt(value):
    return f"{value.normalize():f}"


@admin.register(PlatformSettings)
class PlatformSettingsAdmin(admin.ModelAdmin):
    form = PlatformSettingsForm
    fields = ["commission_percent", "commission_owed_limit", "notify_users"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        # One row only - go straight to editing it.
        obj = PlatformSettings.load()
        return HttpResponseRedirect(reverse("admin:platformconfig_platformsettings_change", args=[obj.pk]))

    def save_model(self, request, obj, form, change):
        before = PlatformSettings.load().commission_percent
        super().save_model(request, obj, form, change)
        after = obj.commission_percent
        if after == before:
            return
        notify = form.cleaned_data.get("notify_users", False)
        CommissionRateChange.objects.create(
            old_percent=before, new_percent=after, changed_by=request.user.get_username(), users_notified=notify
        )
        if notify:
            direction = "increased" if after > before else "decreased"
            Notification.objects.create(
                title=f"FOMEC's service fee has {direction}",
                body=f"The platform fee on each job is now {_fmt(after)}% (it was {_fmt(before)}%). "
                "It applies to jobs finished from now on; jobs already finished keep their old rate.",
                audience=Audience.ALL,
            )


@admin.register(CommissionRateChange)
class CommissionRateChangeAdmin(admin.ModelAdmin):
    list_display = ["changed_at", "old_percent", "new_percent", "changed_by", "users_notified"]
    readonly_fields = ["old_percent", "new_percent", "changed_at", "changed_by", "users_notified"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

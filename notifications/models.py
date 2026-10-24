from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from setup.base_model import BaseModel


class Audience(models.TextChoices):
    ALL = "all", "Everyone"
    OWNERS = "owners", "All car owners"
    PROVIDERS = "providers", "All service providers"
    USER = "user", "One particular user"


class Notification(BaseModel):
    """A message the FOMEC team sends from the admin - it shows up in the bell
    for everyone in the chosen audience."""

    title = models.CharField(max_length=120)
    body = models.TextField(max_length=500, blank=True)
    audience = models.CharField(max_length=20, choices=Audience.choices, default=Audience.ALL)
    # Only used (and required) when the audience is "One particular user".
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="targeted_notifications",
        help_text="Only for 'One particular user'.",
    )
    # A promo code carried by this notification - the bell shows a copy button.
    code = models.CharField(max_length=30, blank=True, editable=False)
    link = models.CharField(
        max_length=200,
        blank=True,
        help_text="Optional page to open when it is clicked, e.g. /mechanic/earnings",
    )

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        if self.audience == Audience.USER and not self.user_id:
            raise ValidationError({"user": "Pick the user this notification is for."})
        if self.audience != Audience.USER and self.user_id:
            raise ValidationError({"user": "Leave this empty unless the audience is 'One particular user'."})

    def __str__(self):
        return self.title

    @classmethod
    def for_user(cls, user):
        """Everything addressed to this user, newest first. People never see
        broadcasts sent before they joined."""
        audiences = Q(audience=Audience.ALL) | Q(audience=Audience.USER, user=user)
        audiences |= Q(audience=Audience.OWNERS) if user.role == "owner" else Q(audience=Audience.PROVIDERS)
        return cls.objects.filter(audiences, is_active=True, created_at__gte=user.date_joined)


class NotificationRead(BaseModel):
    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_reads")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["notification", "user"], name="unique_read_per_user_notification")
        ]

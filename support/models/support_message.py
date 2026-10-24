from django.conf import settings
from django.db import models

from setup.base_model import BaseModel


class MessageSender(models.TextChoices):
    USER = "user", "User"
    ADMIN = "admin", "FOMEC support"


class SupportMessage(BaseModel):
    # Null for messages sent from the public landing-page widget, where
    # there's no logged-in account — those rows carry guest_name/guest_email/
    # conversation_token instead, set together as a group (never a mix of
    # both identity schemes on one row).
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="support_messages",
        null=True,
        blank=True,
    )
    guest_name = models.CharField(max_length=150, blank=True)
    guest_email = models.EmailField(blank=True)
    # Generated client-side and kept in localStorage so an anonymous visitor
    # can reopen the same conversation across page loads without an account.
    conversation_token = models.UUIDField(null=True, blank=True, db_index=True)
    sender = models.CharField(max_length=20, choices=MessageSender.choices)
    body = models.TextField()
    # Only ever flips true for sender=admin rows — the user's own messages
    # need no "have I read this" tracking. Marked read when the user's chat
    # widget fetches the conversation.
    read_by_user = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        who = self.user.username if self.user_id else (self.guest_name or "guest")
        return f"{who} ({self.sender}): {self.body[:40]}"

from django.conf import settings
from django.db import models

from setup.base_model import BaseModel


class MessageSender(models.TextChoices):
    USER = "user", "User"
    ADMIN = "admin", "FOMEC support"


class SupportMessage(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="support_messages"
    )
    sender = models.CharField(max_length=20, choices=MessageSender.choices)
    body = models.TextField()
    # Only ever flips true for sender=admin rows — the user's own messages
    # need no "have I read this" tracking. Marked read when the user's chat
    # widget fetches the conversation.
    read_by_user = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.user.username} ({self.sender}): {self.body[:40]}"

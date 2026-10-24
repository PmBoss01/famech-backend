from django.conf import settings
from django.db import models

from setup.base_model import BaseModel


class JobMessage(BaseModel):
    """Chat between the car owner and the provider who took their job."""

    job = models.ForeignKey("service_requests.Job", on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="job_messages"
    )
    body = models.TextField(max_length=1000)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Message {self.id} on job {self.job_id}"

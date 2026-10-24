from django.db import models

from service_requests.validators import validate_image_size
from setup.base_model import BaseModel


class RequestPhoto(BaseModel):
    """One of up to MAX_PHOTOS fault photos attached to a request."""

    request = models.ForeignKey("service_requests.Request", on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="requests/photos/", validators=[validate_image_size])

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Photo {self.id} on request {self.request_id}"

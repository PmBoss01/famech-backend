from django.conf import settings
from django.db import models

from setup.base_model import BaseModel
from setup.validators import validate_image_size


class VerificationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class IdentityVerification(BaseModel):
    # Keyed by user (not "owner"-specific) so a future mechanic-verification
    # upgrade could reuse this same table without a redesign — this pass
    # only ever creates rows for owners, but nothing here assumes that.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="identity_verification"
    )
    ghana_card_front = models.ImageField(
        upload_to="verification/ghana_card/", validators=[validate_image_size]
    )
    ghana_card_back = models.ImageField(
        upload_to="verification/ghana_card/", validators=[validate_image_size]
    )
    # Required for car owners, optional for providers (enforced in the
    # serializer, since it depends on the user's role).
    drivers_licence = models.ImageField(
        upload_to="verification/drivers_licence/", validators=[validate_image_size], blank=True
    )
    # Optional extra proof for providers: trade certificate, business
    # registration, etc.
    supporting_document = models.ImageField(
        upload_to="verification/supporting/", validators=[validate_image_size], blank=True
    )
    status = models.CharField(
        max_length=20, choices=VerificationStatus.choices, default=VerificationStatus.PENDING
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    def __str__(self):
        return f"{self.user.username} ({self.status})"

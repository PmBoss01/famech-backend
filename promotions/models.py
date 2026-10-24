from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from setup.base_model import BaseModel


class DiscountType(models.TextChoices):
    PERCENT = "percent", "Percent off FOMEC's commission"
    FIXED = "fixed", "Fixed GHS off FOMEC's commission"


class PromoAudience(models.TextChoices):
    ALL_OWNERS = "all_owners", "Any car owner who has the code"
    USER = "user", "One particular car owner"


class PromoCode(BaseModel):
    """A code a car owner can redeem. A discount never changes what the owner
    pays the provider - it comes out of FOMEC's own commission on the job, so
    the provider keeps more and nobody argues about the price."""

    code = models.CharField(max_length=30, unique=True, help_text="Letters and numbers, e.g. WELCOME10. Stored in capitals.")
    description = models.CharField(max_length=160, blank=True, help_text="Shown to the owner, e.g. 'Welcome offer'.")
    discount_type = models.CharField(max_length=10, choices=DiscountType.choices, default=DiscountType.PERCENT)
    value = models.DecimalField(
        max_digits=8, decimal_places=2, help_text="Percent (1-100) or a GHS amount, depending on the type above."
    )
    expires_at = models.DateTimeField(help_text="After this the code can't be redeemed and any unused discount stops working.")
    max_redemptions = models.PositiveIntegerField(
        null=True, blank=True, help_text="How many owners can redeem it in total. Empty = unlimited."
    )
    audience = models.CharField(max_length=12, choices=PromoAudience.choices, default=PromoAudience.ALL_OWNERS)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="targeted_promos",
        help_text="Only for 'One particular car owner'.",
    )
    send_notification = models.BooleanField(
        default=True,
        help_text="When saving a new code, also send it to the owner(s) as a notification in their bell.",
    )
    notified_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def clean(self):
        if self.discount_type == DiscountType.PERCENT and not (Decimal("0") < (self.value or 0) <= Decimal("100")):
            raise ValidationError({"value": "A percentage must be between 1 and 100."})
        if self.discount_type == DiscountType.FIXED and (self.value or 0) <= 0:
            raise ValidationError({"value": "Enter an amount above zero."})
        if self.audience == PromoAudience.USER and not self.user_id:
            raise ValidationError({"user": "Pick the car owner this code is for."})
        if self.audience != PromoAudience.USER and self.user_id:
            raise ValidationError({"user": "Leave this empty unless the audience is one particular car owner."})

    @property
    def is_expired(self):
        return self.expires_at <= timezone.now()

    @property
    def label(self):
        if self.discount_type == DiscountType.PERCENT:
            return f"{self.value.normalize():f}% off FOMEC's fee"
        return f"GHS {self.value:.2f} off FOMEC's fee"

    def __str__(self):
        return self.code


class Redemption(BaseModel):
    """A code an owner has redeemed. It sits in their account until it's used on
    a job (or expires), and is applied to the commission of the next job they pay for."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="promo_redemptions")
    promo = models.ForeignKey(PromoCode, on_delete=models.CASCADE, related_name="redemptions")
    used_job = models.ForeignKey("service_requests.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    used_at = models.DateTimeField(null=True, blank=True)
    discount_applied = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["owner", "promo"], name="unique_redemption_per_owner_code")]

    @property
    def status(self):
        if self.used_at:
            return "used"
        if self.promo.is_expired or not self.promo.is_active:
            return "expired"
        return "active"

    def __str__(self):
        return f"{self.promo.code} -> {self.owner_id}"

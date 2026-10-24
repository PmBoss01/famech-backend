import uuid

from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models

from setup.validators import validate_image_size

phone_number_validator = RegexValidator(
    regex=r"^\+?[0-9\s-]{9,15}$",
    message="Enter a valid phone number (e.g. 0241234567 or +233241234567).",
)


class Role(models.TextChoices):
    OWNER = "owner", "Owner"
    MECHANIC = "mechanic", "Mechanic"


class CustomUser(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.CharField(max_length=20, choices=Role.choices)
    phone_number = models.CharField(
        max_length=20, blank=True, validators=[phone_number_validator]
    )
    avatar = models.ImageField(
        upload_to="avatars/", null=True, blank=True, validators=[validate_image_size]
    )
    notifications_enabled = models.BooleanField(default=True)
    # Off by default — this is the app's record of whether the browser has
    # actually granted geolocation permission, flipped to True only once
    # that's confirmed (see LocationConsentBanner), not a preference a new
    # account starts with unasked.
    location_enabled = models.BooleanField(default=False)
    two_factor_enabled = models.BooleanField(default=False)
    rating_avg = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    rating_count = models.PositiveIntegerField(default=0)

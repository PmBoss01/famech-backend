from django.conf import settings
from django.db import models

from setup.base_model import BaseModel

from .choices import ServiceCategory


WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class MechanicProfile(BaseModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mechanic_profile"
    )
    service_category = models.CharField(
        max_length=20, choices=ServiceCategory.choices, default=ServiceCategory.MECHANIC
    )
    business_name = models.CharField(max_length=255, blank=True)
    bio = models.TextField(blank=True)
    specialties = models.JSONField(default=list, blank=True)
    years_experience = models.PositiveIntegerField(null=True, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    location_landmark = models.CharField(max_length=255, blank=True)
    service_radius_km = models.PositiveIntegerField(default=10)
    is_available = models.BooleanField(default=True)
    is_verified = models.BooleanField(default=False)
    # Optional weekly schedule: {"mon": {"enabled": true, "start": "08:00", "end": "18:00"}, ...}.
    # When use_schedule is on, the provider only receives requests inside it.
    working_hours = models.JSONField(default=dict, blank=True)
    use_schedule = models.BooleanField(default=False)
    # Where in-app payments are paid out (Mobile Money). The Paystack subaccount
    # is created from these - without one, owners can only pay this provider in cash.
    payout_network = models.CharField(
        max_length=12, blank=True, choices=[("mtn", "MTN"), ("vodafone", "Telecel (Vodafone)"), ("airteltigo", "AirtelTigo")]
    )
    payout_number = models.CharField(max_length=15, blank=True)
    payout_account_name = models.CharField(max_length=120, blank=True)
    paystack_subaccount_code = models.CharField(max_length=60, blank=True)
    id_document = models.FileField(upload_to="mechanics/id_documents/", null=True, blank=True)

    class Meta:
        # Keeping the Python class name (and every existing import/FK/
        # related_name built on it) unchanged — renaming it would ripple
        # through mechanics, service_requests and the frontend's mechanics.py
        # for no real benefit. What actually changes with the rebrand from
        # "mechanic-only" to multiple service categories (mechanic,
        # vulcanizer, towing) is the label shown in the DB/admin and the
        # physical table name — both covered here without touching any code
        # that references the model.
        db_table = "service_provider_profiles"
        verbose_name = "Service provider profile"
        verbose_name_plural = "Service provider profiles"
        indexes = [models.Index(fields=["latitude", "longitude"])]

    @property
    def payout_ready(self):
        return bool(self.paystack_subaccount_code)

    def is_open_now(self, now=None):
        """False only when a schedule is in force and right now falls outside it."""
        if not self.use_schedule:
            return True
        from datetime import datetime
        from zoneinfo import ZoneInfo

        now = (now or datetime.now(ZoneInfo("Africa/Accra"))).astimezone(ZoneInfo("Africa/Accra"))
        day = self.working_hours.get(WEEKDAYS[now.weekday()])
        if not day or not day.get("enabled"):
            return False
        current = now.strftime("%H:%M")
        return day["start"] <= current < day["end"]

    def __str__(self):
        return self.business_name or self.user.username

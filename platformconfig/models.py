from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class PlatformSettings(models.Model):
    """The one row of business settings the FOMEC team can change from the admin,
    without touching code or redeploying. The values in settings.py are only the
    starting point used when this row is first created."""

    commission_percent = models.DecimalField(
        "Platform commission (%)",
        max_digits=5,
        decimal_places=2,
        default=Decimal("10"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("50"))],
        help_text="FOMEC's cut of every job, as a % of what the provider charges (0-50). "
        "Applies to jobs finished from now on; jobs already finished keep the rate they were finished at.",
    )
    commission_owed_limit = models.DecimalField(
        "Owed-commission limit (GHS)",
        max_digits=8,
        decimal_places=2,
        default=Decimal("50.00"),
        validators=[MinValueValidator(Decimal("1"))],
        help_text="A provider who owes FOMEC this much commission from cash jobs can't take new jobs until they pay.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Platform settings"
        verbose_name_plural = "Platform settings"

    def save(self, *args, **kwargs):
        self.pk = 1  # there is only ever one row
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass  # the row can't be removed - the platform always needs its settings

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                "commission_percent": getattr(settings, "COMMISSION_PERCENT", Decimal("10")),
                "commission_owed_limit": getattr(settings, "COMMISSION_OWED_LIMIT", Decimal("50.00")),
            },
        )
        return obj

    def __str__(self):
        return "Platform settings"


class CommissionRateChange(models.Model):
    """A record of every change to the commission rate."""

    old_percent = models.DecimalField(max_digits=5, decimal_places=2)
    new_percent = models.DecimalField(max_digits=5, decimal_places=2)
    changed_at = models.DateTimeField(auto_now_add=True)
    changed_by = models.CharField(max_length=150, blank=True)
    users_notified = models.BooleanField(default=False)

    class Meta:
        ordering = ["-changed_at"]

    def __str__(self):
        return f"{self.old_percent}% -> {self.new_percent}%"


def commission_percent():
    return PlatformSettings.load().commission_percent


def commission_owed_limit():
    return PlatformSettings.load().commission_owed_limit

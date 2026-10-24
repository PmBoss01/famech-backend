from django.conf import settings
from django.db import models

from setup.base_model import BaseModel


class CommissionEntry(BaseModel):
    """A signed ledger of the commission a provider owes FOMEC.

    + : commission added after a cash job.
    - : commission recouped from an in-app payout, or paid off by the provider.
    Their balance owed is simply the sum.
    """

    provider = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="commission_entries")
    job = models.ForeignKey("service_requests.Job", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    kind = models.CharField(
        max_length=20,
        choices=[
            ("cash_commission", "Cash job commission"),
            ("recouped", "Recouped from in-app payment"),
            ("paid", "Paid by provider"),
            ("adjustment", "Admin adjustment"),
        ],
    )
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.provider_id} {self.amount} ({self.kind})"

from django.conf import settings
from django.db import models

from setup.base_model import BaseModel


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCESS = "success", "Success"
    FAILED = "failed", "Failed"


class Payment(BaseModel):
    job = models.ForeignKey(
        "service_requests.Job", on_delete=models.CASCADE, related_name="payments", null=True, blank=True
    )
    mechanic = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payments"
    )
    # "job": the owner paying for a finished job (split: provider + FOMEC's commission).
    # "balance": a provider paying off commission they owe from cash jobs.
    kind = models.CharField(max_length=10, default="job", choices=[("job", "Job"), ("balance", "Balance")])
    payer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="payments_made"
    )
    # FOMEC's share of a job payment (commission + any owed balance recouped).
    commission = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Promo discount on FOMEC's commission for this payment, and the voucher behind it.
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    voucher = models.ForeignKey(
        "promotions.Redemption", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    recouped = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    reference = models.CharField(max_length=100, unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    paystack_data = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Payment {self.reference} ({self.status})"

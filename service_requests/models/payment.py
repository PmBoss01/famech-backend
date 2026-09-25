from django.conf import settings
from django.db import models

from setup.base_model import BaseModel


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCESS = "success", "Success"
    FAILED = "failed", "Failed"


class Payment(BaseModel):
    job = models.ForeignKey("service_requests.Job", on_delete=models.CASCADE, related_name="payments")
    mechanic = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payments"
    )
    reference = models.CharField(max_length=100, unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    paystack_data = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Payment {self.reference} ({self.status})"

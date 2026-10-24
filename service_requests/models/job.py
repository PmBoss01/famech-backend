from django.conf import settings
from django.db import models

from setup.base_model import BaseModel


class JobStatus(models.TextChoices):
    # Waiting in line behind the provider currently being offered the request.
    QUEUED = "queued", "Queued"
    PENDING = "pending", "Pending"
    EXPIRED = "expired", "Expired"
    # Another provider accepted first, so this offer closed on its own.
    TAKEN = "taken", "Taken by another provider"
    ACCEPTED = "accepted", "Accepted"
    DECLINED = "declined", "Declined"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class Job(BaseModel):
    request = models.ForeignKey(
        "service_requests.Request", on_delete=models.CASCADE, related_name="jobs"
    )
    mechanic = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="jobs"
    )
    status = models.CharField(max_length=20, choices=JobStatus.choices, default=JobStatus.PENDING)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Providers are offered a request one at a time, nearest first: position 0
    # is offered immediately, the rest wait their turn (see services.py).
    queue_position = models.PositiveSmallIntegerField(default=0)
    # When this provider's turn started - their response window runs from here.
    offered_at = models.DateTimeField(null=True, blank=True)
    # Live position while the provider is on the way (accepted jobs only).
    provider_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    provider_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    provider_location_at = models.DateTimeField(null=True, blank=True)
    # -- Payment, after the job is finished (see services.py) --
    # "none" until the provider finishes; "awaiting" = owner still has to pay;
    # "paid" = settled in app or in cash.
    payment_state = models.CharField(
        max_length=10, default="none", choices=[("none", "None"), ("awaiting", "Awaiting payment"), ("paid", "Paid")]
    )
    payment_method = models.CharField(max_length=10, blank=True, choices=[("in_app", "In app"), ("cash", "Cash")])
    # What the owner says they paid, when paid in cash (the provider's figure is `price`).
    owner_reported_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # The amount the commission was worked out on, and the commission itself.
    settled_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    commission_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # The platform commission rate in force when the provider finished the job - a
    # later rate change never alters what a finished job costs.
    commission_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    # How much of FOMEC's commission an owner's promo code waived on this job.
    # (commission_amount is what FOMEC actually took, after this.)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Provider and owner reported different cash amounts - for admin review.
    amount_disputed = models.BooleanField(default=False)
    paid_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["request", "mechanic"], name="unique_job_per_request_mechanic"
            )
        ]

    def __str__(self):
        return f"Job {self.id} ({self.status})"

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from setup.base_model import BaseModel


class Rating(BaseModel):
    job = models.ForeignKey("service_requests.Job", on_delete=models.CASCADE, related_name="ratings")
    rater = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_given"
    )
    ratee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_received"
    )
    score = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["job", "rater"], name="unique_rating_per_job_rater")
        ]

    def __str__(self):
        return f"Rating {self.score}/5 ({self.rater_id} -> {self.ratee_id})"

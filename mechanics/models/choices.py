from django.db import models


class ServiceCategory(models.TextChoices):
    MECHANIC = "mechanic", "Mechanic"
    VULCANIZER = "vulcanizer", "Vulcanizer"
    TOWING = "towing", "Towing"

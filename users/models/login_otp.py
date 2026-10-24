from django.conf import settings
from django.db import models
from django.utils import timezone

from setup.base_model import BaseModel

OTP_LIFETIME_MINUTES = 10


class LoginOTP(BaseModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="login_otps")
    code = models.CharField(max_length=6)
    expires_at = models.DateTimeField()
    consumed = models.BooleanField(default=False)

    def is_valid(self, code: str) -> bool:
        return not self.consumed and self.code == code and timezone.now() < self.expires_at

    def __str__(self):
        return f"OTP for {self.user.username} ({'consumed' if self.consumed else 'pending'})"

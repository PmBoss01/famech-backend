from .change_password import ChangePasswordView
from .identity_verification import IdentityVerificationView
from .me import MeView
from .password_reset import PasswordResetConfirmView, PasswordResetRequestView
from .register import RegisterView

__all__ = [
    "ChangePasswordView",
    "IdentityVerificationView",
    "MeView",
    "PasswordResetConfirmView",
    "PasswordResetRequestView",
    "RegisterView",
]

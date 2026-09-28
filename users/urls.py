from django.urls import path

from users.views import (
    ChangePasswordView,
    IdentityVerificationView,
    MeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegisterView,
)

app_name = "users"

urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path("me/", MeView.as_view(), name="me"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="password-reset"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
    path("verification/", IdentityVerificationView.as_view(), name="verification"),
    path("change-password/", ChangePasswordView.as_view(), name="change-password"),
]

import secrets

from django.contrib.auth import authenticate
from django.contrib.auth.models import update_last_login
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from users.emails import send_login_otp_email
from users.models import LoginOTP
from users.models.login_otp import OTP_LIFETIME_MINUTES

# Same error shape simplejwt's own TokenObtainPairView returns for bad
# credentials — this view replaces it at the same URL, so anything already
# handling that response (the frontend's generic "incorrect username or
# password" message) keeps working unchanged.
NO_ACTIVE_ACCOUNT = {"detail": "No active account found with the given credentials", "code": "no_active_account"}


def _issue_tokens(user) -> dict:
    refresh = RefreshToken.for_user(user)
    update_last_login(None, user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class LoginView(APIView):
    """Drop-in replacement for TokenObtainPairView at the same URL — identical
    response for accounts without 2FA, and a two_factor_required flag instead
    of tokens for accounts with it, until the code is verified."""

    permission_classes = [AllowAny]

    def post(self, request):
        username = request.data.get("username")
        password = request.data.get("password")
        user = authenticate(request, username=username, password=password)
        if user is None or not user.is_active:
            return Response(NO_ACTIVE_ACCOUNT, status=status.HTTP_401_UNAUTHORIZED)

        if not user.two_factor_enabled:
            return Response(_issue_tokens(user), status=status.HTTP_200_OK)

        # A stale code left over from an earlier attempt shouldn't stay valid
        # to guess against once a new one has been issued.
        LoginOTP.objects.filter(user=user, consumed=False).update(consumed=True)
        code = f"{secrets.randbelow(1_000_000):06d}"
        LoginOTP.objects.create(
            user=user, code=code, expires_at=timezone.now() + timezone.timedelta(minutes=OTP_LIFETIME_MINUTES)
        )
        send_login_otp_email(user, code)
        return Response(
            {"two_factor_required": True, "user_id": str(user.id)},
            status=status.HTTP_200_OK,
        )


class VerifyLoginOtpView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        user_id = request.data.get("user_id")
        code = request.data.get("code")
        if not user_id or not code:
            return Response({"detail": "user_id and code are required."}, status=status.HTTP_400_BAD_REQUEST)

        otp = (
            LoginOTP.objects.filter(user_id=user_id, consumed=False)
            .order_by("-created_at")
            .first()
        )
        if otp is None or not otp.is_valid(code):
            return Response({"detail": "Invalid or expired code."}, status=status.HTTP_400_BAD_REQUEST)

        otp.consumed = True
        otp.save(update_fields=["consumed"])
        return Response(_issue_tokens(otp.user), status=status.HTTP_200_OK)

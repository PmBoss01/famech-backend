from django.urls import reverse
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from users.emails import send_owner_verification_submitted_email
from users.models import IdentityVerification, VerificationStatus
from users.serializers import IdentityVerificationSerializer
from setup.permissions import IsOwnerRole


class IdentityVerificationView(GenericAPIView):
    permission_classes = [IsAuthenticated, IsOwnerRole]
    serializer_class = IdentityVerificationSerializer

    def get_object(self):
        return IdentityVerification.objects.filter(user=self.request.user).first()

    def _notify_admin(self, request, verification):
        admin_url = request.build_absolute_uri(
            reverse("admin:users_identityverification_change", args=[verification.id])
        )
        send_owner_verification_submitted_email(request.user, admin_url)

    def get(self, request):
        instance = self.get_object()
        if instance is None:
            raise NotFound("No verification submitted yet.")
        return Response(self.get_serializer(instance).data)

    def post(self, request):
        if self.get_object() is not None:
            return Response(
                {"detail": "You've already submitted verification documents. Use PATCH to resubmit."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save(user=request.user)
        self._notify_admin(request, instance)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def patch(self, request):
        instance = self.get_object()
        if instance is None:
            raise NotFound("No verification submitted yet — use POST first.")
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        # Resubmitting always resets to pending review, clearing any prior
        # rejection reason — this is a fresh review, not an edit of the old one.
        instance = serializer.save(status=VerificationStatus.PENDING, rejection_reason="", reviewed_at=None)
        self._notify_admin(request, instance)
        return Response(serializer.data)

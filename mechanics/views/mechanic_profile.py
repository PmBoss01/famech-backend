from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from mechanics.models import MechanicProfile
from mechanics.services import sync_verified_starting_rating
from mechanics.serializers import MechanicProfileSerializer
from mechanics.services import sync_payout_subaccount
from users.models import IdentityVerification, VerificationStatus
from setup.permissions import IsMechanicRole


class MechanicProfileView(GenericAPIView):
    permission_classes = [IsMechanicRole]
    serializer_class = MechanicProfileSerializer

    def get_object(self):
        try:
            return MechanicProfile.objects.get(user=self.request.user)
        except MechanicProfile.DoesNotExist:
            raise NotFound("Mechanic profile not found.")

    def get(self, request):
        serializer = self.get_serializer(self.get_object())
        return Response(serializer.data)

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # A provider whose identity was approved before they created their
        # business profile should start out verified.
        already_verified = IdentityVerification.objects.filter(
            user=request.user, status=VerificationStatus.APPROVED
        ).exists()
        profile = serializer.save(user=request.user, is_verified=already_verified)
        if profile.payout_number:
            sync_payout_subaccount(profile)
        if already_verified:
            sync_verified_starting_rating(request.user, True)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def patch(self, request):
        instance = self.get_object()
        before = (instance.payout_network, instance.payout_number, instance.payout_account_name)
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        profile = serializer.save()
        if (profile.payout_network, profile.payout_number, profile.payout_account_name) != before:
            sync_payout_subaccount(profile)
        return Response(serializer.data)

from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from setup.permissions import IsOwnerRole

from .models import Redemption
from .serializers import RedemptionSerializer
from .services import PromoError, redeem_code


class MyDiscountsView(ListAPIView):
    """Every code the signed-in owner has redeemed - active, used and expired."""

    permission_classes = [IsAuthenticated, IsOwnerRole]
    serializer_class = RedemptionSerializer
    pagination_class = None

    def get_queryset(self):
        return Redemption.objects.filter(owner=self.request.user).select_related("promo")


class RedeemView(APIView):
    permission_classes = [IsAuthenticated, IsOwnerRole]

    def post(self, request):
        try:
            redemption = redeem_code(request.user, request.data.get("code"))
        except PromoError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(RedemptionSerializer(redemption).data, status=status.HTTP_201_CREATED)

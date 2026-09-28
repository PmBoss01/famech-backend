from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from mechanics.serializers import NearbyMechanicSerializer, NearbyQuerySerializer
from mechanics.services import find_nearby
from setup.permissions import IsOwnerRole


class NearbyMechanicsView(GenericAPIView):
    """Read-only browse endpoint for the owner dashboard map — separate from
    the job-dispatch flow in service_requests, this never creates anything,
    just shows nearby verified/available providers of the selected category."""

    permission_classes = [IsAuthenticated, IsOwnerRole]
    serializer_class = NearbyMechanicSerializer

    def get(self, request):
        query = NearbyQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data

        providers = find_nearby(
            data["latitude"],
            data["longitude"],
            data["service_category"],
            limit=30,
            search_radius_km=data["radius_km"],
        )
        return Response(self.get_serializer(providers, many=True).data)

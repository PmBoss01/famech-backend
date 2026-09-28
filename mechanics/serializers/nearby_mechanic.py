from rest_framework import serializers

from mechanics.models import MechanicProfile, ServiceCategory


class NearbyQuerySerializer(serializers.Serializer):
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    service_category = serializers.ChoiceField(choices=ServiceCategory.choices)
    radius_km = serializers.IntegerField(required=False, min_value=1, max_value=50, default=50)


class NearbyMechanicSerializer(serializers.ModelSerializer):
    distance_km = serializers.FloatField(read_only=True)
    rating_avg = serializers.DecimalField(
        source="user.rating_avg", max_digits=3, decimal_places=2, read_only=True, allow_null=True
    )
    rating_count = serializers.IntegerField(source="user.rating_count", read_only=True)

    class Meta:
        model = MechanicProfile
        fields = [
            "id",
            "business_name",
            "service_category",
            "latitude",
            "longitude",
            "location_landmark",
            "distance_km",
            "rating_avg",
            "rating_count",
        ]

from rest_framework import serializers

from .models import Redemption


class RedemptionSerializer(serializers.ModelSerializer):
    code = serializers.CharField(source="promo.code")
    description = serializers.CharField(source="promo.description")
    label = serializers.CharField(source="promo.label")
    expires_at = serializers.DateTimeField(source="promo.expires_at")
    status = serializers.CharField(read_only=True)

    class Meta:
        model = Redemption
        fields = ["id", "code", "description", "label", "expires_at", "status", "used_at", "discount_applied", "created_at"]

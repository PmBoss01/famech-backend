from rest_framework import serializers

from users.models import IdentityVerification


class IdentityVerificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = IdentityVerification
        fields = [
            "id",
            "ghana_card_front",
            "ghana_card_back",
            "drivers_licence",
            "status",
            "rejection_reason",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "status", "rejection_reason", "created_at", "updated_at"]

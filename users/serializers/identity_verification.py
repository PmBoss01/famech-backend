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
            "supporting_document",
            "status",
            "rejection_reason",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {
            "drivers_licence": {"required": False},
            "supporting_document": {"required": False},
        }
        read_only_fields = ["id", "status", "rejection_reason", "reviewed_at", "created_at", "updated_at"]

    def validate(self, attrs):
        user = self.context["request"].user
        if user.role == "owner":
            has_licence = attrs.get("drivers_licence") or (
                self.instance and self.instance.drivers_licence
            )
            if not has_licence:
                raise serializers.ValidationError({"drivers_licence": "Driver's licence is required."})
        return attrs

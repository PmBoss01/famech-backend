from rest_framework import serializers

from support.models import SupportMessage


class SupportMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupportMessage
        fields = ["id", "sender", "body", "read_by_user", "created_at"]
        read_only_fields = ["id", "sender", "read_by_user", "created_at"]

from rest_framework import serializers

from support.models import SupportMessage


class GuestSupportMessageSerializer(serializers.ModelSerializer):
    conversation_token = serializers.UUIDField()
    guest_name = serializers.CharField(max_length=150)
    guest_email = serializers.EmailField()

    class Meta:
        model = SupportMessage
        fields = ["id", "conversation_token", "guest_name", "guest_email", "sender", "body", "read_by_user", "created_at"]
        read_only_fields = ["id", "sender", "read_by_user", "created_at"]

from rest_framework import serializers

from service_requests.models import JobMessage


class JobMessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = JobMessage
        fields = ["id", "body", "sender_name", "is_mine", "created_at"]
        read_only_fields = ["id", "sender_name", "is_mine", "created_at"]

    def get_sender_name(self, obj):
        return obj.sender.get_full_name() or obj.sender.username

    def get_is_mine(self, obj):
        request = self.context.get("request")
        return bool(request and request.user.id == obj.sender_id)

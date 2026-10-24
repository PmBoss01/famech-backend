from rest_framework import serializers

from service_requests.serializers.photos import photo_urls

from service_requests.models import Request


class RequestSummarySerializer(serializers.ModelSerializer):
    photo_urls = serializers.SerializerMethodField()

    """Lightweight nested view of a Request for embedding on a Job response —
    just enough for a mechanic to review the fault before accepting/declining."""

    class Meta:
        model = Request
        fields = [
            "id",
            "service_category",
            "description",
            "latitude",
            "longitude",
            "location_landmark",
            "photo",
            "photo_urls",
            "edited_at",
            "audio",
            "vehicle_make",
            "vehicle_model",
            "vehicle_year",
        ]

    def get_photo_urls(self, obj):
        return photo_urls(obj, self.context.get("request"))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data.get("photo") and data["photo_urls"]:
            data["photo"] = data["photo_urls"][0]
        return data

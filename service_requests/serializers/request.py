from django.utils import timezone
from rest_framework import serializers

from service_requests.serializers.photos import MAX_PHOTOS, photo_urls
from service_requests.validators import validate_image_size

from service_requests.models import JobStatus, Request, RequestPhoto
from service_requests.serializers.job import JobOfferSummarySerializer


class RequestSerializer(serializers.ModelSerializer):
    jobs = serializers.SerializerMethodField()
    search_state = serializers.SerializerMethodField()
    # Up to six fault photos, sent as repeated "photos" files; read back as `photo_urls`.
    photos = serializers.ListField(
        child=serializers.ImageField(validators=[validate_image_size]),
        write_only=True,
        required=False,
        max_length=MAX_PHOTOS,
    )
    photo_urls = serializers.SerializerMethodField()
    # A short summary only; the detail belongs in photos / the voice note.
    description = serializers.CharField(max_length=200)

    class Meta:
        model = Request
        fields = [
            "id",
            "owner",
            "service_category",
            "description",
            "latitude",
            "longitude",
            "location_landmark",
            "photo",
            "photos",
            "photo_urls",
            "audio",
            "vehicle_make",
            "vehicle_model",
            "vehicle_year",
            "status",
            "jobs",
            "search_state",
            "cancel_reason",
            "edited_at",
            "created_at",
        ]
        read_only_fields = ["id", "owner", "status", "jobs", "created_at", "cancel_reason", "edited_at", "service_category"]

    def get_photo_urls(self, obj):
        return photo_urls(obj, self.context.get("request"))

    def create(self, validated_data):
        photos = validated_data.pop("photos", [])
        request_obj = super().create(validated_data)
        RequestPhoto.objects.bulk_create([RequestPhoto(request=request_obj, image=image) for image in photos])
        return request_obj

    # What an owner can change after sending. Not the service type (that would
    # re-route the whole request), the photos or the voice note.
    EDITABLE = {
        "description", "location_landmark", "latitude", "longitude",
        "vehicle_make", "vehicle_model", "vehicle_year",
    }

    def update(self, instance, validated_data):
        if instance.status not in ("pending", "accepted"):
            raise serializers.ValidationError("Only an open request can be edited.")
        validated_data.pop("photos", None)
        changes = {k: v for k, v in validated_data.items() if k in self.EDITABLE}
        changed = any(str(getattr(instance, k)) != str(v) for k, v in changes.items())
        for field, value in changes.items():
            setattr(instance, field, value)
        if changed:
            instance.edited_at = timezone.now()
        instance.save()
        return instance

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Older screens only know a single `photo` - give them the first one.
        if not data.get("photo") and data["photo_urls"]:
            data["photo"] = data["photo_urls"][0]
        return data

    def get_search_state(self, obj):
        # "searching": a provider is currently being asked (or is waiting in
        # line); "exhausted": nobody is left to ask and nobody accepted.
        if obj.status != "pending":
            return None
        live = [j for j in obj.jobs.all() if j.status in (JobStatus.PENDING, JobStatus.QUEUED)]
        return "searching" if live else "exhausted"

    def get_jobs(self, obj):
        # Providers still waiting their turn are not offers yet - owners only
        # see who has actually been asked (or answered).
        visible = [job for job in obj.jobs.all() if job.status != JobStatus.QUEUED]
        return JobOfferSummarySerializer(visible, many=True, context=self.context).data

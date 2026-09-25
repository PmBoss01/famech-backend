from rest_framework import serializers

from service_requests.models import Job, PaymentStatus, Rating
from service_requests.serializers.request_summary import RequestSummarySerializer
from users.serializers import UserSerializer


class JobSerializer(serializers.ModelSerializer):
    mechanic = UserSerializer(read_only=True)
    request = RequestSummarySerializer(read_only=True)
    rated_by_me = serializers.SerializerMethodField()
    is_paid = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = [
            "id",
            "request",
            "mechanic",
            "status",
            "price",
            "responded_at",
            "completed_at",
            "rated_by_me",
            "is_paid",
            "created_at",
        ]
        read_only_fields = ["id", "request", "mechanic", "status", "responded_at", "completed_at", "created_at"]

    def get_rated_by_me(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        return Rating.objects.filter(job=obj, rater=request.user).exists()

    def get_is_paid(self, obj):
        return obj.payments.filter(status=PaymentStatus.SUCCESS).exists()


class JobOfferSummarySerializer(serializers.ModelSerializer):
    """Lightweight nested view of a Job for embedding on a Request's detail response."""

    mechanic_name = serializers.CharField(source="mechanic.username", read_only=True)
    mechanic_verified = serializers.BooleanField(
        source="mechanic.mechanic_profile.is_verified", default=False, read_only=True
    )
    mechanic_rating_avg = serializers.DecimalField(
        source="mechanic.rating_avg", max_digits=3, decimal_places=2, read_only=True, allow_null=True
    )
    mechanic_rating_count = serializers.IntegerField(source="mechanic.rating_count", read_only=True)
    rated_by_me = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = [
            "id",
            "mechanic_name",
            "mechanic_verified",
            "mechanic_rating_avg",
            "mechanic_rating_count",
            "status",
            "price",
            "rated_by_me",
        ]

    def get_rated_by_me(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        return Rating.objects.filter(job=obj, rater=request.user).exists()

from datetime import timedelta

from django.conf import settings
from rest_framework import serializers

from mechanics.services import haversine_km
from platformconfig.models import commission_percent

from service_requests.models import Job, JobStatus, PaymentStatus, Rating
from service_requests.serializers.request_summary import RequestSummarySerializer
from users.serializers import UserSerializer


class JobSerializer(serializers.ModelSerializer):
    mechanic = UserSerializer(read_only=True)
    request = RequestSummarySerializer(read_only=True)
    rated_by_me = serializers.SerializerMethodField()
    is_paid = serializers.SerializerMethodField()
    distance_km = serializers.SerializerMethodField()
    expires_at = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    owner_phone = serializers.SerializerMethodField()
    owner_avatar = serializers.SerializerMethodField()
    cancel_reason = serializers.CharField(source="request.cancel_reason", read_only=True)
    commission_percent = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = [
            "id",
            "request",
            "offered_at",
            "cancel_reason",
            "commission_percent",
            "payment_state",
            "payment_method",
            "settled_amount",
            "commission_amount",
            "discount_amount",
            "amount_disputed",
            "distance_km",
            "expires_at",
            "owner_name",
            "owner_phone",
            "owner_avatar",
            "mechanic",
            "status",
            "price",
            "responded_at",
            "completed_at",
            "rated_by_me",
            "is_paid",
            "created_at",
        ]
        read_only_fields = [
            "id", "request", "mechanic", "status", "responded_at", "completed_at", "created_at", "price",
            "payment_state", "payment_method", "settled_amount", "commission_amount", "discount_amount",
            "amount_disputed",
        ]

    def get_commission_percent(self, obj):
        # The rate this job was finished at; until it's finished, the current rate.
        percent = obj.commission_percent if obj.commission_percent is not None else commission_percent()
        return f"{percent.normalize():f}"

    def get_rated_by_me(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        return Rating.objects.filter(job=obj, rater=request.user).exists()

    def get_is_paid(self, obj):
        return obj.payments.filter(status=PaymentStatus.SUCCESS).exists()

    def get_distance_km(self, obj):
        profile = getattr(obj.mechanic, "mechanic_profile", None)
        if profile is None or profile.latitude is None or profile.longitude is None:
            return None
        return round(
            haversine_km(profile.latitude, profile.longitude, obj.request.latitude, obj.request.longitude), 1
        )

    def get_expires_at(self, obj):
        # Only an unanswered request has a response deadline.
        if obj.status != JobStatus.PENDING:
            return None
        return (obj.offered_at or obj.created_at) + timedelta(minutes=settings.REQUEST_RESPONSE_WINDOW_MINUTES)

    # The owner's contact details are only shared once the provider has
    # actually taken the job.
    def _owner_visible(self, obj):
        return obj.status in (JobStatus.ACCEPTED, JobStatus.COMPLETED)

    def get_owner_name(self, obj):
        if not self._owner_visible(obj):
            return None
        owner = obj.request.owner
        return owner.get_full_name() or owner.username

    def get_owner_avatar(self, obj):
        # Like the name and phone, only shared once the provider has taken the job.
        avatar = obj.request.owner.avatar
        if not self._owner_visible(obj) or not avatar:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(avatar.url) if request else avatar.url

    def get_owner_phone(self, obj):
        return obj.request.owner.phone_number if self._owner_visible(obj) else None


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
    mechanic_avatar = serializers.SerializerMethodField()
    mechanic_phone = serializers.SerializerMethodField()
    mechanic_latitude = serializers.SerializerMethodField()
    mechanic_longitude = serializers.SerializerMethodField()
    mechanic_location_at = serializers.SerializerMethodField()
    expires_at = serializers.SerializerMethodField()
    provider_payout_ready = serializers.SerializerMethodField()
    mechanic_profile_id = serializers.SerializerMethodField()
    promo_preview = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = [
            "id",
            "expires_at",
            "offered_at",
            "payment_state",
            "payment_method",
            "provider_payout_ready",
            "mechanic_profile_id",
            "discount_amount",
            "promo_preview",
            "mechanic_avatar",
            "mechanic_phone",
            "mechanic_latitude",
            "mechanic_longitude",
            "mechanic_location_at",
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

    def get_mechanic_avatar(self, obj):
        avatar = obj.mechanic.avatar
        if not avatar:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(avatar.url) if request else avatar.url

    # Contact details and live position are only shared once the provider has
    # taken the job - and the position stops being shared once it's completed.
    def get_mechanic_phone(self, obj):
        if obj.status in (JobStatus.ACCEPTED, JobStatus.COMPLETED):
            return obj.mechanic.phone_number
        return None

    def get_mechanic_latitude(self, obj):
        return obj.provider_latitude if obj.status == JobStatus.ACCEPTED else None

    def get_mechanic_longitude(self, obj):
        return obj.provider_longitude if obj.status == JobStatus.ACCEPTED else None

    def get_mechanic_location_at(self, obj):
        return obj.provider_location_at if obj.status == JobStatus.ACCEPTED else None

    def get_expires_at(self, obj):
        # When this provider's window to accept runs out (only while they're being asked).
        if obj.status != JobStatus.PENDING:
            return None
        return (obj.offered_at or obj.created_at) + timedelta(minutes=settings.REQUEST_RESPONSE_WINDOW_MINUTES)

    def get_provider_payout_ready(self, obj):
        profile = getattr(obj.mechanic, "mechanic_profile", None)
        return bool(profile and profile.payout_ready)

    def get_promo_preview(self, obj):
        """For the owner, before they pay: the discount that'll be applied to
        FOMEC's commission on this job (or None if they have no usable code)."""
        request = self.context.get("request")
        if not request or obj.payment_state != "awaiting" or not obj.price:
            return None
        if request.user.id != obj.request.owner_id:
            return None
        from promotions.services import best_voucher
        from service_requests.services import job_commission

        voucher, saving = best_voucher(request.user, job_commission(obj, obj.price))
        if voucher is None or saving <= 0:
            return None
        return {"code": voucher.promo.code, "discount": f"{saving:.2f}"}

    def get_mechanic_profile_id(self, obj):
        # Lets the owner's map tell the live trip pin apart from that same provider's static pin.
        profile = getattr(obj.mechanic, "mechanic_profile", None)
        return str(profile.id) if profile else None

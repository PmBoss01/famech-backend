from django.conf import settings
from django.db.models import Q
from requests import RequestException
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from service_requests import paystack, routing
from service_requests.models import Job, JobStatus, Payment, PaymentStatus, Rating
from service_requests.serializers import JobSerializer, RatingSerializer
from platformconfig.models import commission_owed_limit, commission_percent
from service_requests.models import CommissionEntry
from service_requests.services import (
    PaymentError,
    accept_job,
    job_commission,
    decline_job,
    expire_stale_offers,
    finish_job,
    is_commission_blocked,
    mark_payment_success,
    owed_balance,
    record_rating,
    start_balance_payment,
)
from setup.permissions import IsJobMechanic, IsMechanicRole


class JobViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = JobSerializer
    permission_classes = [IsAuthenticated, IsMechanicRole]

    def get_queryset(self):
        expire_stale_offers()
        user = self.request.user
        if self.action in ("rate", "route"):
            queryset = Job.objects.filter(Q(mechanic=user) | Q(request__owner=user))
        else:
            # Queued jobs are the provider's future turn - invisible until offered.
            queryset = Job.objects.filter(mechanic=user).exclude(status=JobStatus.QUEUED)
        status_param = self.request.query_params.get("status")
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset

    def get_permissions(self):
        if self.action in ("accept", "decline", "finish", "location"):
            return [IsAuthenticated(), IsMechanicRole(), IsJobMechanic()]
        if self.action in ("rate", "route"):
            return [IsAuthenticated()]
        return super().get_permissions()

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        job = self.get_object()
        if job.status != JobStatus.PENDING:
            return Response({"detail": "Job is no longer pending."}, status=400)
        if is_commission_blocked(request.user):
            return Response(
                {
                    "detail": f"You owe GHS {owed_balance(request.user)} in commission. Settle it on your Earnings "
                    "page to keep taking jobs.",
                    "code": "commission_owed",
                },
                status=403,
            )
        accept_job(job)
        return Response(self.get_serializer(job).data)

    @action(detail=True, methods=["post"])
    def decline(self, request, pk=None):
        job = self.get_object()
        if job.status != JobStatus.PENDING:
            return Response({"detail": "Job is no longer pending."}, status=400)
        decline_job(job)
        return Response(self.get_serializer(job).data)

    @action(detail=True, methods=["post"])
    def finish(self, request, pk=None):
        """Work done: the provider says what they charged, and payment is settled
        with the owner (in app or cash) against that amount."""
        job = self.get_object()
        if job.status != JobStatus.ACCEPTED:
            return Response({"detail": "Only an accepted job can be finished."}, status=400)
        field = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("1"))
        try:
            amount = field.run_validation(request.data.get("amount"))
        except serializers.ValidationError as exc:
            return Response({"amount": exc.detail}, status=400)
        finish_job(job, amount)
        return Response(self.get_serializer(job).data)

    @action(detail=False, methods=["get"])
    def balance(self, request):
        """Commission the provider owes from cash jobs, and what it blocks."""
        owed = owed_balance(request.user)
        entries = CommissionEntry.objects.filter(provider=request.user)[:20]
        return Response(
            {
                "owed": f"{owed:.2f}",
                "limit": f"{commission_owed_limit():.2f}",
                "blocked": is_commission_blocked(request.user),
                "commission_percent": f"{commission_percent().normalize():f}",
                "entries": [
                    {"id": str(e.id), "amount": f"{e.amount:.2f}", "kind": e.kind, "created_at": e.created_at}
                    for e in entries
                ],
            }
        )

    @action(detail=False, methods=["post"])
    def settle_balance(self, request):
        """Pay off what's owed through Paystack; returns the checkout URL."""
        try:
            payment, url = start_balance_payment(request.user)
        except PaymentError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response({"reference": payment.reference, "authorization_url": url}, status=201)

    @action(detail=False, methods=["post"])
    def verify_balance(self, request):
        reference = request.data.get("reference")
        if not reference:
            return Response({"detail": "reference is required."}, status=400)
        try:
            result = paystack.verify_transaction(reference)
        except RequestException:
            return Response({"detail": "Could not reach Paystack to verify this payment."}, status=502)
        data = result.get("data") or {}
        if result.get("status") and data.get("status") == "success":
            mark_payment_success(reference, paystack_data=data)
        return self.balance(request)

    @action(detail=True, methods=["post"])
    def rate(self, request, pk=None):
        job = self.get_object()
        if job.status != JobStatus.COMPLETED:
            return Response({"detail": "Only completed jobs can be rated."}, status=400)

        # Only the car owner rates, and only the provider is rated - providers
        # never rate owners.
        if request.user.id != job.request.owner_id:
            return Response({"detail": "Only the car owner can rate this job."}, status=403)
        ratee = job.mechanic
        # An account can't rate itself under another name: same phone number = same person.
        if request.user.phone_number and request.user.phone_number == ratee.phone_number:
            return Response({"detail": "You can't rate this provider."}, status=403)

        serializer = RatingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if Rating.objects.filter(job=job, rater=request.user).exists():
            return Response({"detail": "You've already rated this job."}, status=400)

        rating = record_rating(
            job=job,
            rater=request.user,
            ratee=ratee,
            score=serializer.validated_data["score"],
            comment=serializer.validated_data.get("comment", ""),
        )
        return Response(RatingSerializer(rating).data, status=201)

    @action(detail=True, methods=["post"])
    def location(self, request, pk=None):
        """The provider's current position, posted regularly while on the way."""
        job = self.get_object()
        if job.status != JobStatus.ACCEPTED:
            return Response({"detail": "Only an accepted job can share a live location."}, status=400)
        lat, lon = request.data.get("latitude"), request.data.get("longitude")
        try:
            lat_f, lon_f = float(lat), float(lon)
        except (TypeError, ValueError):
            return Response({"detail": "latitude and longitude are required."}, status=400)
        if not (-90 <= lat_f <= 90 and -180 <= lon_f <= 180):
            return Response({"detail": "Coordinates out of range."}, status=400)
        job.provider_latitude = round(Decimal(str(lat_f)), 6)
        job.provider_longitude = round(Decimal(str(lon_f)), 6)
        job.provider_location_at = timezone.now()
        job.save(update_fields=["provider_latitude", "provider_longitude", "provider_location_at", "updated_at"])
        return Response(status=204)

    @action(detail=True, methods=["get"])
    def route(self, request, pk=None):
        """The road route from the provider's last position to the customer, with
        the time left in current traffic. Readable by the job's owner and provider."""
        job = self.get_object()
        if job.status != JobStatus.ACCEPTED:
            return Response({"detail": "Only an accepted job has a live route."}, status=400)
        if job.provider_latitude is None or job.provider_longitude is None:
            return Response({"detail": "The provider hasn't shared a location yet."}, status=409)
        if not routing.is_configured():
            return Response({"detail": "Road routing isn't set up."}, status=503)
        origin = (float(job.provider_latitude), float(job.provider_longitude))
        destination = (float(job.request.latitude), float(job.request.longitude))
        try:
            route = routing.cached_route(job_id=job.id, origin=origin, destination=destination)
        except routing.RoutingUnavailable as exc:
            return Response({"detail": str(exc)}, status=503)
        return Response(
            {
                **route,
                "origin": {"latitude": origin[0], "longitude": origin[1]},
                "destination": {"latitude": destination[0], "longitude": destination[1]},
            }
        )

    @action(detail=False, methods=["get"])
    def earnings(self, request):
        """What the provider has charged on finished jobs, FOMEC's commission on it,
        and what's still unpaid or owed."""
        today = timezone.now().date()
        week_start = today - timedelta(days=today.weekday())
        month_start = today.replace(day=1)
        finished = list(
            Job.objects.filter(mechanic=request.user, status=JobStatus.COMPLETED, completed_at__isnull=False)
            .select_related("request__owner")
            .order_by("-completed_at")
        )

        def amount_of(job):
            return job.settled_amount if job.settled_amount is not None else (job.price or Decimal("0"))

        def commission_of(job):
            return job.commission_amount if job.commission_amount is not None else job_commission(job, amount_of(job))

        def money(value):
            return f"{Decimal(value).quantize(Decimal('0.01'))}"

        def gross(since=None):
            return sum((amount_of(j) for j in finished if since is None or j.completed_at.date() >= since), Decimal("0"))

        def fees(since=None):
            return sum((commission_of(j) for j in finished if since is None or j.completed_at.date() >= since), Decimal("0"))

        daily = []
        for offset in range(13, -1, -1):
            day = today - timedelta(days=offset)
            day_jobs = [j for j in finished if j.completed_at.date() == day]
            daily.append(
                {
                    "date": day.isoformat(),
                    "amount": money(sum((amount_of(j) for j in day_jobs), Decimal("0"))),
                    "jobs": len(day_jobs),
                }
            )

        awaiting = sum((amount_of(j) for j in finished if j.payment_state == "awaiting"), Decimal("0"))
        recent = [
            {
                "id": str(job.id),
                "description": job.request.description,
                "price": money(amount_of(job)),
                "completed_at": job.completed_at,
                "owner_name": job.request.owner.get_full_name() or job.request.owner.username,
                "payment_state": job.payment_state,
                "payment_method": job.payment_method,
                "commission": money(commission_of(job)),
            }
            for job in finished[:10]
        ]

        return Response(
            {
                "today": money(gross(today)),
                "week": money(gross(week_start)),
                "month": money(gross(month_start)),
                "all_time": money(gross()),
                "jobs_completed": len(finished),
                "commission_percent": f"{commission_percent().normalize():f}",
                "commission_all_time": money(fees()),
                "commission_month": money(fees(month_start)),
                "net_all_time": money(gross() - fees()),
                "net_month": money(gross(month_start) - fees(month_start)),
                "awaiting_payment": money(awaiting),
                "owed_balance": money(owed_balance(request.user)),
                "owed_limit": money(commission_owed_limit()),
                "daily": daily,
                "recent": recent,
            }
        )

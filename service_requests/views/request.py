from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from service_requests.exceptions import OwnerNotVerified
from requests import RequestException
from rest_framework import serializers

from service_requests import paystack
from service_requests.models import Job, JobStatus, Request
from service_requests.serializers import RequestSerializer
from service_requests.services import (
    PaymentError,
    cancel_request,
    create_offers,
    expire_stale_offers,
    mark_payment_success,
    record_cash_payment,
    requeue_offers,
    start_job_payment,
)
from setup.permissions import IsOwnerRole, IsRequestOwner
from users.models import IdentityVerification, Role, VerificationStatus


class RequestViewSet(viewsets.ModelViewSet):
    serializer_class = RequestSerializer
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.action == "create":
            return [IsAuthenticated(), IsOwnerRole()]
        if self.action in ("update", "partial_update", "destroy", "retry", "cancel", "pay", "verify_payment", "cash_paid"):
            return [IsAuthenticated(), IsOwnerRole(), IsRequestOwner()]
        return [IsAuthenticated()]

    def get_queryset(self):
        expire_stale_offers()
        user = self.request.user
        if user.role == Role.MECHANIC:
            return Request.objects.filter(jobs__mechanic=user, is_active=True).distinct()
        return Request.objects.filter(owner=user, is_active=True)

    def perform_create(self, serializer):
        verification_status = (
            IdentityVerification.objects.filter(user=self.request.user)
            .values_list("status", flat=True)
            .first()
        )
        if verification_status != VerificationStatus.APPROVED:
            raise OwnerNotVerified()

        request_obj = serializer.save(owner=self.request.user)
        create_offers(request_obj)

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        """Search again after every nearby provider declined or let it lapse."""
        request_obj = self.get_object()
        if request_obj.status != "pending":
            return Response({"detail": "This request is no longer open."}, status=400)
        requeue_offers(request_obj)
        return Response(self.get_serializer(request_obj).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """Owner cancels their request, with a reason (a preset or their own words)."""
        request_obj = self.get_object()
        if request_obj.status not in ("pending", "accepted"):
            return Response({"detail": "This request can no longer be cancelled."}, status=400)
        reason = str(request.data.get("reason", "")).strip()
        if not reason:
            return Response({"reason": ["Please tell us why you're cancelling."]}, status=400)
        cancel_request(request_obj, reason[:500])
        return Response(self.get_serializer(request_obj).data)

    def _job_to_pay(self, request_obj):
        return request_obj.jobs.filter(status=JobStatus.COMPLETED).first()

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        """Owner pays for the finished job in app - returns the Paystack checkout URL."""
        request_obj = self.get_object()
        job = self._job_to_pay(request_obj)
        if job is None:
            return Response({"detail": "There's nothing to pay for yet."}, status=400)
        try:
            payment, url = start_job_payment(job, request.user)
        except PaymentError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response({"reference": payment.reference, "authorization_url": url}, status=201)

    @action(detail=True, methods=["post"])
    def verify_payment(self, request, pk=None):
        """Called when Paystack sends the owner back, to confirm the payment."""
        request_obj = self.get_object()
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
        return Response(self.get_serializer(request_obj).data)

    @action(detail=True, methods=["post"])
    def cash_paid(self, request, pk=None):
        """Owner confirms they paid the provider in cash, and how much. If their
        figure differs from the provider's, the job is flagged for review."""
        request_obj = self.get_object()
        job = self._job_to_pay(request_obj)
        if job is None:
            return Response({"detail": "There's nothing to pay for yet."}, status=400)
        raw = request.data.get("amount")
        amount = None
        if raw not in (None, ""):
            try:
                amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=1).run_validation(raw)
            except serializers.ValidationError as exc:
                return Response({"amount": exc.detail}, status=400)
        try:
            record_cash_payment(job, request.user, amount)
        except PaymentError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(self.get_serializer(request_obj).data)

    def destroy(self, request, *args, **kwargs):
        """Remove a request the owner no longer wants to see. Only one that's
        over - nobody took it (expired) or it was cancelled - can go; an ongoing
        one has to be cancelled first, and a completed one is a record (payments
        hang off it). It's hidden, not erased."""
        request_obj = self.get_object()
        expired = request_obj.status == "pending" and not request_obj.jobs.filter(status__in=["pending", "queued"]).exists()
        if not (expired or request_obj.status == "cancelled"):
            return Response(
                {"detail": "Only an expired or cancelled request can be deleted. Cancel an ongoing one instead."},
                status=400,
            )
        # An expired request has no live offers left, but make sure none linger.
        request_obj.jobs.filter(status__in=["pending", "queued"]).update(status=JobStatus.CANCELLED)
        request_obj.is_active = False
        request_obj.save(update_fields=["is_active", "updated_at"])
        return Response(status=204)

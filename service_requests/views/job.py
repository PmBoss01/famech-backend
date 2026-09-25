from django.conf import settings
from django.db.models import Q
from requests import RequestException
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from service_requests import paystack
from service_requests.models import Job, JobStatus, Rating
from service_requests.serializers import JobSerializer, RatingSerializer
from service_requests.services import (
    accept_job,
    complete_job,
    decline_job,
    initiate_payment,
    job_is_paid,
    mark_payment_success,
    record_rating,
)
from setup.permissions import IsJobMechanic, IsMechanicRole


class JobViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = JobSerializer
    permission_classes = [IsAuthenticated, IsMechanicRole]

    def get_queryset(self):
        user = self.request.user
        if self.action == "rate":
            queryset = Job.objects.filter(Q(mechanic=user) | Q(request__owner=user))
        else:
            queryset = Job.objects.filter(mechanic=user)
        status_param = self.request.query_params.get("status")
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset

    def get_permissions(self):
        if self.action in ("accept", "decline", "complete", "initiate_payment", "verify_payment"):
            return [IsAuthenticated(), IsMechanicRole(), IsJobMechanic()]
        if self.action == "rate":
            return [IsAuthenticated()]
        return super().get_permissions()

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        job = self.get_object()
        if job.status != JobStatus.PENDING:
            return Response({"detail": "Job is no longer pending."}, status=400)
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
    def complete(self, request, pk=None):
        job = self.get_object()
        if job.status != JobStatus.ACCEPTED:
            return Response({"detail": "Job must be accepted before it can be completed."}, status=400)
        if not job_is_paid(job):
            return Response(
                {"detail": f"Pay the GHS {settings.LEAD_FEE_AMOUNT} lead fee before marking this job complete."},
                status=400,
            )
        complete_job(job)
        return Response(self.get_serializer(job).data)

    @action(detail=True, methods=["post"])
    def initiate_payment(self, request, pk=None):
        job = self.get_object()
        if job.status == JobStatus.PENDING:
            return Response({"detail": "Accept the job before paying the lead fee."}, status=400)
        payment = initiate_payment(job, request.user)
        return Response(
            {
                "reference": payment.reference,
                "amount": str(payment.amount),
                "public_key": settings.PAYSTACK_PUBLIC_KEY,
            },
            status=201,
        )

    @action(detail=True, methods=["post"])
    def verify_payment(self, request, pk=None):
        job = self.get_object()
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

        return Response(self.get_serializer(job).data)

    @action(detail=True, methods=["post"])
    def rate(self, request, pk=None):
        job = self.get_object()
        if job.status != JobStatus.COMPLETED:
            return Response({"detail": "Only completed jobs can be rated."}, status=400)

        # get_queryset() above already scopes "rate" to jobs where request.user
        # is the mechanic or the request owner, so get_object() guarantees one
        # of those two here — no third branch needed.
        ratee = job.request.owner if request.user.id == job.mechanic_id else job.mechanic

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

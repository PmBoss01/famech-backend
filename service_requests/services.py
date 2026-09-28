from uuid import uuid4

from django.conf import settings
from django.db.models import Avg, Count
from django.utils import timezone

from mechanics.services import find_nearby
from service_requests.models import Job, JobStatus, Payment, PaymentStatus, Rating, RequestStatus


def find_nearest_mechanics(lat, lon, service_category, limit=5, search_radius_km=50):
    return find_nearby(lat, lon, service_category, limit=limit, search_radius_km=search_radius_km)


def accept_job(job):
    now = timezone.now()
    job.status = JobStatus.ACCEPTED
    job.responded_at = now
    job.save(update_fields=["status", "responded_at", "updated_at"])

    request = job.request
    request.status = RequestStatus.ACCEPTED
    request.save(update_fields=["status", "updated_at"])

    Job.objects.filter(request=request, status=JobStatus.PENDING).exclude(id=job.id).update(
        status=JobStatus.DECLINED, responded_at=now
    )
    return job


def decline_job(job):
    job.status = JobStatus.DECLINED
    job.responded_at = timezone.now()
    job.save(update_fields=["status", "responded_at", "updated_at"])
    return job


def complete_job(job):
    now = timezone.now()
    job.status = JobStatus.COMPLETED
    job.completed_at = now
    job.save(update_fields=["status", "completed_at", "updated_at"])

    request = job.request
    request.status = RequestStatus.COMPLETED
    request.save(update_fields=["status", "updated_at"])
    return job


def record_rating(job, rater, ratee, score, comment=""):
    rating = Rating.objects.create(job=job, rater=rater, ratee=ratee, score=score, comment=comment)

    aggregate = ratee.ratings_received.aggregate(avg=Avg("score"), count=Count("id"))
    ratee.rating_avg = aggregate["avg"]
    ratee.rating_count = aggregate["count"]
    ratee.save(update_fields=["rating_avg", "rating_count"])

    return rating


def job_is_paid(job):
    return job.payments.filter(status=PaymentStatus.SUCCESS).exists()


def initiate_payment(job, mechanic):
    reference = f"famech-{job.id}-{uuid4().hex[:8]}"
    return Payment.objects.create(
        job=job,
        mechanic=mechanic,
        reference=reference,
        amount=settings.LEAD_FEE_AMOUNT,
        status=PaymentStatus.PENDING,
    )


def mark_payment_success(reference, paystack_data=None):
    try:
        payment = Payment.objects.get(reference=reference)
    except Payment.DoesNotExist:
        return None

    if payment.status == PaymentStatus.SUCCESS:
        return payment

    payment.status = PaymentStatus.SUCCESS
    payment.paystack_data = paystack_data or {}
    payment.save(update_fields=["status", "paystack_data", "updated_at"])
    return payment

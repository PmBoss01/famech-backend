from uuid import uuid4

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db.models import Max, Q, Sum
from django.utils import timezone

import requests

from mechanics.services import find_nearby
import platformconfig.models as platform
from promotions import services as promos
from service_requests import paystack
from service_requests.models import CommissionEntry, Job, JobStatus, Payment, PaymentStatus, Rating, RequestStatus


def find_nearest_mechanics(lat, lon, service_category, limit=5, search_radius_km=50):
    return find_nearby(lat, lon, service_category, limit=limit, search_radius_km=search_radius_km)


def response_cutoff():
    return timezone.now() - timedelta(minutes=settings.REQUEST_RESPONSE_WINDOW_MINUTES)


def candidate_providers(request_obj):
    """Who a request should be offered to, nearest first: everyone whose own
    service radius covers the customer (up to REQUEST_MAX_CANDIDATES), topped
    up with the next-nearest available providers if that's fewer than
    REQUEST_MIN_CANDIDATES."""
    providers = list(
        find_nearest_mechanics(
            request_obj.latitude,
            request_obj.longitude,
            request_obj.service_category,
            limit=settings.REQUEST_MAX_CANDIDATES,
        )
    )
    shortfall = settings.REQUEST_MIN_CANDIDATES - len(providers)
    if shortfall > 0:
        have = {p.id for p in providers}
        extras = find_nearby(
            request_obj.latitude,
            request_obj.longitude,
            request_obj.service_category,
            limit=settings.REQUEST_MIN_CANDIDATES + len(providers),
            search_radius_km=settings.REQUEST_FALLBACK_RADIUS_KM,
            ignore_service_radius=True,
        )
        providers += [p for p in extras if p.id not in have][:shortfall]
    return providers


def create_offers(request_obj):
    """Queue the request for the nearest providers (whose own service radius
    covers the car) and offer it to the closest few first."""
    mechanics = candidate_providers(request_obj)
    now = timezone.now()
    Job.objects.bulk_create(
        [
            Job(
                request=request_obj,
                mechanic=mechanic.user,
                queue_position=position,
                status=JobStatus.PENDING if position < settings.REQUEST_OFFER_BATCH_SIZE else JobStatus.QUEUED,
                offered_at=now if position < settings.REQUEST_OFFER_BATCH_SIZE else None,
            )
            for position, mechanic in enumerate(mechanics)
        ]
    )


def requeue_offers(request_obj):
    """Owner-triggered "search again": everyone who previously declined or let
    it lapse goes back in line, any newly eligible providers are added, and the
    nearest few are offered the request afresh."""
    if request_obj.status != RequestStatus.PENDING:
        return
    request_obj.jobs.filter(status__in=[JobStatus.DECLINED, JobStatus.EXPIRED]).update(
        status=JobStatus.QUEUED, offered_at=None, responded_at=None
    )
    known = set(request_obj.jobs.values_list("mechanic_id", flat=True))
    candidates = [
        m
        for m in candidate_providers(request_obj)
        if m.user_id not in known
    ]
    next_position = (request_obj.jobs.aggregate(m=Max("queue_position"))["m"] or 0) + 1
    Job.objects.bulk_create(
        [
            Job(request=request_obj, mechanic=m.user, queue_position=next_position + i, status=JobStatus.QUEUED)
            for i, m in enumerate(candidates)
        ]
    )
    offer_next(request_obj)


def offer_next(request_obj):
    """Top the request's live offers back up to the batch size from the queue,
    nearest first. Returns the jobs newly offered."""
    if request_obj.status != RequestStatus.PENDING:
        return []
    open_slots = settings.REQUEST_OFFER_BATCH_SIZE - request_obj.jobs.filter(status=JobStatus.PENDING).count()
    if open_slots <= 0:
        return []
    now = timezone.now()
    promoted = list(request_obj.jobs.filter(status=JobStatus.QUEUED).order_by("queue_position")[:open_slots])
    for job in promoted:
        job.status = JobStatus.PENDING
        job.offered_at = now
        job.save(update_fields=["status", "offered_at", "updated_at"])
    return promoted


def expire_stale_offers():
    """Offers a provider let lapse move on to the next provider in line.
    Runs lazily whenever jobs/requests are read - no background worker needed."""
    cutoff = response_cutoff()
    stale = Job.objects.filter(status=JobStatus.PENDING).filter(
        Q(offered_at__lt=cutoff) | Q(offered_at__isnull=True, created_at__lt=cutoff)
    )
    for job in stale.select_related("request"):
        job.status = JobStatus.EXPIRED
        job.responded_at = timezone.now()
        job.save(update_fields=["status", "responded_at", "updated_at"])
        offer_next(job.request)


def accept_job(job):
    now = timezone.now()
    job.status = JobStatus.ACCEPTED
    job.responded_at = now
    job.save(update_fields=["status", "responded_at", "updated_at"])

    request = job.request
    request.status = RequestStatus.ACCEPTED
    request.save(update_fields=["status", "updated_at"])

    # Anyone still in line is simply dropped - they were never offered it.
    Job.objects.filter(request=request, status=JobStatus.QUEUED).delete()
    Job.objects.filter(request=request, status=JobStatus.PENDING).exclude(id=job.id).update(
        status=JobStatus.TAKEN, responded_at=now
    )
    return job


def decline_job(job):
    job.status = JobStatus.DECLINED
    job.responded_at = timezone.now()
    job.save(update_fields=["status", "responded_at", "updated_at"])
    offer_next(job.request)
    return job


def cancel_request(request_obj, reason):
    """The owner cancels. Anyone still being offered it (or in line) is
    released, and a provider who had already accepted is told it's off."""
    now = timezone.now()
    request_obj.status = RequestStatus.CANCELLED
    request_obj.cancel_reason = reason
    request_obj.cancelled_at = now
    request_obj.save(update_fields=["status", "cancel_reason", "cancelled_at", "updated_at"])

    Job.objects.filter(request=request_obj, status=JobStatus.QUEUED).delete()
    Job.objects.filter(
        request=request_obj, status__in=[JobStatus.PENDING, JobStatus.ACCEPTED]
    ).update(status=JobStatus.CANCELLED, responded_at=now)


def complete_job(job):
    now = timezone.now()
    job.status = JobStatus.COMPLETED
    job.completed_at = now
    job.save(update_fields=["status", "completed_at", "updated_at"])

    request = job.request
    request.status = RequestStatus.COMPLETED
    request.save(update_fields=["status", "updated_at"])
    return job


TWO_PLACES = Decimal("0.01")


def recompute_rating(ratee):
    """Weighted average of a provider's ratings (see RATING_PRIOR_* in settings).

    Only each owner's first RATING_MAX_PER_OWNER ratings count, so one friendly
    owner can't lift a provider on their own; `rating_count` is the number that
    count, which is what the formula (and the number shown to owners) uses."""
    per_owner = {}
    scores = []
    for rater_id, score in ratee.ratings_received.order_by("created_at").values_list("rater_id", "score"):
        per_owner[rater_id] = per_owner.get(rater_id, 0) + 1
        if per_owner[rater_id] <= settings.RATING_MAX_PER_OWNER:
            scores.append(score)

    if scores:
        weight = Decimal(settings.RATING_PRIOR_WEIGHT)
        total = weight * settings.RATING_PRIOR_VALUE + sum(Decimal(x) for x in scores)
        ratee.rating_avg = (total / (weight + len(scores))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    ratee.rating_count = len(scores)
    ratee.save(update_fields=["rating_avg", "rating_count"])


def record_rating(job, rater, ratee, score, comment=""):
    rating = Rating.objects.create(job=job, rater=rater, ratee=ratee, score=score, comment=comment)
    recompute_rating(ratee)
    return rating


class PaymentError(Exception):
    """A payment step that can't proceed - the message is safe to show the user."""




def commission_for(amount, percent=None):
    """FOMEC's commission on `amount`, at `percent` (default: the current rate)."""
    percent = platform.commission_percent() if percent is None else Decimal(percent)
    return (Decimal(amount) * percent / Decimal(100)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def job_commission(job, amount):
    """Commission for a job at the rate it was finished at."""
    return commission_for(amount, job.commission_percent)


def owed_balance(user):
    """Commission this provider owes FOMEC (from cash jobs), never below zero."""
    total = CommissionEntry.objects.filter(provider=user).aggregate(t=Sum("amount"))["t"] or Decimal("0")
    return max(total, Decimal("0"))


def is_commission_blocked(user):
    return owed_balance(user) >= platform.commission_owed_limit()


def finish_job(job, amount):
    """The provider's work is done and they name what they charged. Payment
    (in app or cash) is then settled with the owner against that amount."""
    now = timezone.now()
    job.price = Decimal(amount).quantize(TWO_PLACES)
    job.status = JobStatus.COMPLETED
    job.completed_at = now
    job.payment_state = "awaiting"
    job.commission_percent = platform.commission_percent()
    job.save(update_fields=["price", "status", "completed_at", "payment_state", "commission_percent", "updated_at"])

    request = job.request
    request.status = RequestStatus.COMPLETED
    request.save(update_fields=["status", "updated_at"])
    return job


def _require_awaiting(job):
    if job.status != JobStatus.COMPLETED or job.payment_state != "awaiting" or not job.price:
        raise PaymentError("There's nothing to pay for on this job right now.")


def _callback(path):
    return f"{settings.FRONTEND_URL.rstrip('/')}{path}"


def start_job_payment(job, owner):
    """Owner pays in app. Paystack splits it: the provider's payout account gets
    the amount less FOMEC's commission (plus any commission they still owe from
    cash jobs, recouped here), and FOMEC keeps its share."""
    _require_awaiting(job)
    profile = getattr(job.mechanic, "mechanic_profile", None)
    if profile is None or not profile.payout_ready:
        raise PaymentError("This provider can't take in-app payments yet - please pay them in cash.")
    if not paystack.is_configured():
        raise PaymentError("In-app payments aren't switched on yet - please pay in cash.")

    amount = job.price
    full_commission = job_commission(job, amount)
    # An owner's promo code waives part of FOMEC's commission - never of what they pay.
    voucher, discount = promos.best_voucher(owner, full_commission)
    commission = full_commission - discount
    recoup = min(owed_balance(job.mechanic), max(Decimal("0"), amount - commission))
    platform_share = commission + recoup

    payment = Payment.objects.create(
        job=job,
        mechanic=job.mechanic,
        payer=owner,
        kind="job",
        reference=f"famech-{job.id.hex[:12]}-{uuid4().hex[:8]}",
        amount=amount,
        commission=commission,
        discount=discount,
        voucher=voucher,
        recouped=recoup,
        status=PaymentStatus.PENDING,
    )
    try:
        data = paystack.initialize_transaction(
            email=owner.email or f"{owner.username}@famech.app",
            amount_pesewas=int(amount * 100),
            reference=payment.reference,
            callback_url=_callback(f"/owner/requests/{job.request_id}"),
            subaccount=profile.paystack_subaccount_code,
            transaction_charge_pesewas=int(platform_share * 100),
            metadata={"job_id": str(job.id), "kind": "job"},
        )
    except requests.RequestException:
        payment.status = PaymentStatus.FAILED
        payment.save(update_fields=["status", "updated_at"])
        raise PaymentError("Couldn't reach the payment service. Please try again.")
    return payment, data["authorization_url"]


def start_balance_payment(provider):
    """Provider pays off the commission they owe (no split - it all goes to FOMEC)."""
    owed = owed_balance(provider)
    if owed <= 0:
        raise PaymentError("You don't owe any commission.")
    if not paystack.is_configured():
        raise PaymentError("Online payments aren't switched on yet.")
    payment = Payment.objects.create(
        job=None,
        mechanic=provider,
        payer=provider,
        kind="balance",
        reference=f"famech-bal-{uuid4().hex[:16]}",
        amount=owed,
        status=PaymentStatus.PENDING,
    )
    try:
        data = paystack.initialize_transaction(
            email=provider.email or f"{provider.username}@famech.app",
            amount_pesewas=int(owed * 100),
            reference=payment.reference,
            callback_url=_callback("/mechanic/earnings"),
            metadata={"kind": "balance"},
        )
    except requests.RequestException:
        payment.status = PaymentStatus.FAILED
        payment.save(update_fields=["status", "updated_at"])
        raise PaymentError("Couldn't reach the payment service. Please try again.")
    return payment, data["authorization_url"]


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

    if payment.kind == "job" and payment.job_id:
        job = payment.job
        job.payment_state = "paid"
        job.payment_method = "in_app"
        job.paid_at = timezone.now()
        job.settled_amount = payment.amount
        job.commission_amount = payment.commission
        job.discount_amount = payment.discount
        job.save(
            update_fields=[
                "payment_state", "payment_method", "paid_at", "settled_amount", "commission_amount",
                "discount_amount", "updated_at",
            ]
        )
        if payment.voucher_id and payment.discount > 0 and payment.voucher.used_at is None:
            promos.mark_used(payment.voucher, job, payment.discount)
        if payment.recouped > 0:
            CommissionEntry.objects.create(
                provider=job.mechanic, job=job, amount=-payment.recouped, kind="recouped",
                note="Recouped from an in-app payment",
            )
    elif payment.kind == "balance":
        CommissionEntry.objects.create(provider=payment.mechanic, amount=-payment.amount, kind="paid", note="Paid by provider")
    return payment


def record_cash_payment(job, owner, reported_amount=None):
    """The owner says they paid the provider in cash. The commission can't be
    collected by Paystack, so it's added to what the provider owes. If the
    owner's figure differs from the provider's, the higher one counts and the
    job is flagged for review."""
    _require_awaiting(job)
    provider_amount = job.price
    reported = Decimal(reported_amount).quantize(TWO_PLACES) if reported_amount is not None else provider_amount
    effective = max(provider_amount, reported)
    full_commission = job_commission(job, effective)
    voucher, discount = promos.best_voucher(owner, full_commission)
    commission = full_commission - discount

    job.payment_state = "paid"
    job.payment_method = "cash"
    job.owner_reported_amount = reported
    job.settled_amount = effective
    job.commission_amount = commission
    job.discount_amount = discount
    job.amount_disputed = reported != provider_amount
    job.paid_at = timezone.now()
    job.save(
        update_fields=[
            "payment_state", "payment_method", "owner_reported_amount", "settled_amount",
            "commission_amount", "discount_amount", "amount_disputed", "paid_at", "updated_at",
        ]
    )
    if voucher is not None and discount > 0:
        promos.mark_used(voucher, job, discount)
    CommissionEntry.objects.create(
        provider=job.mechanic, job=job, amount=commission, kind="cash_commission",
        note="Commission on a cash job",
    )
    return job

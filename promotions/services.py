from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from .models import DiscountType, PromoAudience, PromoCode, Redemption

TWO_PLACES = Decimal("0.01")


class PromoError(Exception):
    """Why a code can't be redeemed - the message is safe to show the owner."""


def redeem_code(owner, raw_code):
    code = (raw_code or "").strip().upper()
    if not code:
        raise PromoError("Enter a promo code.")
    try:
        promo = PromoCode.objects.get(code=code, is_active=True)
    except PromoCode.DoesNotExist:
        raise PromoError("That code isn't valid. Check it and try again.")

    if promo.is_expired:
        raise PromoError("That code has expired.")
    if promo.audience == PromoAudience.USER and promo.user_id != owner.id:
        # Same wording as an unknown code, so codes can't be guessed at.
        raise PromoError("That code isn't valid. Check it and try again.")

    with transaction.atomic():
        if Redemption.objects.filter(owner=owner, promo=promo).exists():
            raise PromoError("You've already redeemed this code.")
        if promo.max_redemptions is not None and promo.redemptions.count() >= promo.max_redemptions:
            raise PromoError("Sorry, this code has been fully redeemed.")
        return Redemption.objects.create(owner=owner, promo=promo)


def active_redemptions(owner):
    """Unused, unexpired vouchers - soonest to expire first so none are wasted."""
    now = timezone.now()
    return (
        Redemption.objects.filter(
            owner=owner, used_at__isnull=True, promo__is_active=True, promo__expires_at__gt=now
        )
        .select_related("promo")
        .order_by("promo__expires_at", "created_at")
    )


def discount_amount(redemption, commission):
    """How much of FOMEC's commission this voucher waives (never more than the commission)."""
    promo = redemption.promo
    if promo.discount_type == DiscountType.PERCENT:
        raw = Decimal(commission) * promo.value / Decimal(100)
    else:
        raw = promo.value
    return min(Decimal(commission), raw.quantize(TWO_PLACES, rounding=ROUND_HALF_UP))


def best_voucher(owner, commission):
    """The voucher worth using on a job with this commission, and what it saves."""
    best, saving = None, Decimal("0")
    for redemption in active_redemptions(owner):
        amount = discount_amount(redemption, commission)
        if amount > saving:
            best, saving = redemption, amount
    return best, saving


def mark_used(redemption, job, amount):
    redemption.used_job = job
    redemption.used_at = timezone.now()
    redemption.discount_applied = amount
    redemption.save(update_fields=["used_job", "used_at", "discount_applied", "updated_at"])

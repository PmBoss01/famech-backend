from decimal import Decimal
from math import asin, cos, radians, sin, sqrt

from django.db.models import F, FloatField, Value
from django.db.models.functions import ACos, Cast, Cos, Greatest, Least, Radians, Sin

from mechanics.models import MechanicProfile

EARTH_RADIUS_KM = 6371

# Platform acknowledgement: every identity-verified provider (mechanic,
# vulcanizer or towing) starts with 1 star so car owners can see FOMEC has
# vouched for them. rating_count stays 0 so it reads as a baseline — once car
# owners leave real reviews, the average is recomputed from those ratings and
# replaces it.
VERIFIED_STARTING_RATING = Decimal("1.00")


def sync_verified_starting_rating(user, verified):
    if user.rating_count != 0:
        return
    if verified and user.rating_avg is None:
        user.rating_avg = VERIFIED_STARTING_RATING
    elif not verified and user.rating_avg == VERIFIED_STARTING_RATING:
        user.rating_avg = None
    else:
        return
    user.save(update_fields=["rating_avg"])


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(radians, (float(lat1), float(lon1), float(lat2), float(lon2)))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(min(1.0, sqrt(a)))


def find_nearby(
    lat,
    lon,
    service_category,
    limit=5,
    search_radius_km=50,
    require_available=True,
    require_verified=True,
    ignore_service_radius=False,
):
    lat = float(lat)
    lon = float(lon)
    lat_delta = search_radius_km / 111.0
    lon_delta = search_radius_km / (111.0 * max(cos(radians(lat)), 0.01))

    # latitude/longitude are DecimalFields; cast to FloatField so they don't
    # clash with the plain-float lat/lon literals in the same expression
    # (mixing Decimal and Float arithmetic makes Django's ORM unable to
    # infer a single output_field and raises FieldError).
    db_lat = Cast(F("latitude"), output_field=FloatField())
    db_lon = Cast(F("longitude"), output_field=FloatField())

    haversine_arg = Sin(Radians(lat)) * Sin(Radians(db_lat)) + Cos(Radians(lat)) * Cos(
        Radians(db_lat)
    ) * Cos(Radians(db_lon) - Radians(lon))
    # Clamp to [-1, 1]: float rounding can push this a hair past 1.0 for
    # near-coincident points, which makes SQLite's ACOS() raise a domain error.
    clamped = Greatest(Value(-1.0), Least(Value(1.0), haversine_arg))

    queryset = MechanicProfile.objects.filter(
        service_category=service_category,
        latitude__range=(lat - lat_delta, lat + lat_delta),
        longitude__range=(lon - lon_delta, lon + lon_delta),
    )
    if require_available:
        queryset = queryset.filter(is_available=True)
    if require_verified:
        queryset = queryset.filter(is_verified=True)

    ranked = queryset.annotate(distance_km=EARTH_RADIUS_KM * ACos(clamped))
    # Dispatch only reaches providers whose own service radius covers the
    # customer; browsing the map shows every active provider regardless.
    if not ignore_service_radius:
        ranked = ranked.filter(distance_km__lte=F("service_radius_km"))
    ranked = ranked.order_by("distance_km")
    if not require_available:
        return list(ranked[:limit])
    # Providers on a schedule only count while they're open. The schedule lives
    # in JSON, so it's applied here rather than in the query (over-fetch a bit
    # so closed shops near the front don't starve the result).
    from service_requests.services import is_commission_blocked  # deferred: avoids a circular import

    open_now = [p for p in ranked[: max(limit * 4, 50)] if p.is_open_now() and not is_commission_blocked(p.user)]
    return open_now[:limit]


PAYSTACK_BANK_CODES = {"mtn": "MTN", "vodafone": "VOD", "airteltigo": "ATL"}


def sync_payout_subaccount(profile):
    """Create the Paystack payout destination for these Mobile Money details.
    Safe to call any time: with no Paystack key (local development) or if
    Paystack says no, the provider simply isn't payout-ready yet and owners are
    offered cash instead."""
    from requests import RequestException

    from service_requests import paystack

    profile.paystack_subaccount_code = ""
    if profile.payout_network and profile.payout_number and profile.payout_account_name and paystack.is_configured():
        try:
            profile.paystack_subaccount_code = paystack.create_subaccount(
                business_name=profile.business_name or profile.payout_account_name,
                settlement_bank=PAYSTACK_BANK_CODES[profile.payout_network],
                account_number=profile.payout_number,
            )
        except (RequestException, KeyError):
            pass
    profile.save(update_fields=["paystack_subaccount_code", "updated_at"])

from math import cos, radians

from django.db.models import F, FloatField, Value
from django.db.models.functions import ACos, Cast, Cos, Greatest, Least, Radians, Sin

from mechanics.models import MechanicProfile

EARTH_RADIUS_KM = 6371


def find_nearby(
    lat,
    lon,
    service_category,
    limit=5,
    search_radius_km=50,
    require_available=True,
    require_verified=True,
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

    return (
        queryset.annotate(distance_km=EARTH_RADIUS_KM * ACos(clamped))
        .filter(distance_km__lte=F("service_radius_km"))
        .order_by("distance_km")[:limit]
    )

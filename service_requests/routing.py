"""Road routes and ETAs for the live tracking map, from open routing services.

Providers (settings.ROUTING_PROVIDER):
  - "openrouteservice": api.openrouteservice.org, free with an API key
    (daily and per-minute quotas apply, see their plans page).
  - "valhalla": your own Valhalla server (settings.VALHALLA_URL), loaded with
    OpenStreetMap data for Ghana. No quotas, but you run the server.

Both are built on OpenStreetMap, so there is no live traffic: times come from
road type and speed limits. ROUTE_TIME_FACTOR scales them to match reality.

To stay inside free quotas, a trip's route is planned once and reused. It is
planned again only when the provider has driven off it, or when it has got old
(and never more often than ROUTE_MIN_SECONDS, so GPS jitter can't cause a burst
of requests).
"""

import logging
import math
import re
import time

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

ORS_URL = "https://api.openrouteservice.org/v2/directions/driving-car"


class RoutingUnavailable(Exception):
    """Routing isn't set up, or the routing service couldn't give a route."""


def is_configured() -> bool:
    provider = settings.ROUTING_PROVIDER
    if provider == "openrouteservice":
        return bool(settings.OPENROUTESERVICE_API_KEY)
    if provider == "valhalla":
        return bool(settings.VALHALLA_URL)
    return False


# ---- Providers ---------------------------------------------------------------
# Each returns {"polyline", "polyline_precision", "duration_seconds", "distance_meters"}.


def _openrouteservice(origin, destination) -> dict:
    response = requests.post(
        ORS_URL,
        json={"coordinates": [[origin[1], origin[0]], [destination[1], destination[0]]]},
        headers={"Authorization": settings.OPENROUTESERVICE_API_KEY, "Content-Type": "application/json"},
        timeout=10,
    )
    response.raise_for_status()
    routes = response.json().get("routes") or []
    if not routes:
        raise RoutingUnavailable("No road route found between these points.")
    route = routes[0]
    return {
        "polyline": route["geometry"],
        "polyline_precision": 5,
        "duration_seconds": round(route["summary"]["duration"]),
        "distance_meters": round(route["summary"]["distance"]),
    }


def _valhalla(origin, destination) -> dict:
    response = requests.post(
        f"{settings.VALHALLA_URL.rstrip('/')}/route",
        json={
            "locations": [{"lat": origin[0], "lon": origin[1]}, {"lat": destination[0], "lon": destination[1]}],
            "costing": "auto",
            "directions_options": {"units": "kilometers"},
        },
        timeout=10,
    )
    response.raise_for_status()
    trip = response.json().get("trip") or {}
    legs = trip.get("legs") or []
    if not legs:
        raise RoutingUnavailable("No road route found between these points.")
    summary = trip["summary"]
    return {
        "polyline": legs[0]["shape"],
        "polyline_precision": 6,  # Valhalla encodes to 6 decimal places
        "duration_seconds": round(summary["time"]),
        "distance_meters": round(summary["length"] * 1000),
    }


PROVIDERS = {"openrouteservice": _openrouteservice, "valhalla": _valhalla}


def compute_route(*, origin: tuple[float, float], destination: tuple[float, float]) -> dict:
    """A driving route from origin to destination. Points are (lat, lon)."""
    if not is_configured():
        raise RoutingUnavailable("Routing isn't configured.")
    try:
        route = PROVIDERS[settings.ROUTING_PROVIDER](origin, destination)
    except RoutingUnavailable:
        raise
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("Routing request failed: %s", exc)
        raise RoutingUnavailable("The routing service didn't answer.") from exc
    route["duration_seconds"] = round(route["duration_seconds"] * settings.ROUTE_TIME_FACTOR)
    return route


# ---- Reusing a route while the provider stays on it --------------------------


def decode_polyline(encoded: str, precision: int = 5) -> list[tuple[float, float]]:
    """Google's encoded polyline format, as (lat, lon) points."""
    factor = 10**precision
    points, index, lat, lon = [], 0, 0, 0
    while index < len(encoded):
        for axis in (0, 1):
            result = shift = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if axis == 0:
                lat += delta
            else:
                lon += delta
        points.append((lat / factor, lon / factor))
    return points


def distance_from_route_meters(points: list[tuple[float, float]], point: tuple[float, float]) -> float:
    """How far a point is from the nearest part of a route, in metres."""
    if not points:
        return math.inf
    lat0 = math.radians(point[0])
    metres_per_degree = 111_320.0

    def xy(p):
        return ((p[1] - point[1]) * metres_per_degree * math.cos(lat0), (p[0] - point[0]) * metres_per_degree)

    best = math.inf
    for a, b in zip(points, points[1:] or points):
        ax, ay = xy(a)
        bx, by = xy(b)
        dx, dy = bx - ax, by - ay
        length_sq = dx * dx + dy * dy
        t = 0.0 if length_sq == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length_sq))
        best = min(best, math.hypot(ax + dx * t, ay + dy * t))
    return best


def cached_route(*, job_id, origin: tuple[float, float], destination: tuple[float, float]) -> dict:
    """The job's route, planned again only when it is needed: there isn't one
    yet, the provider has left it, or it is old."""
    key = f"job-route:{job_id}"
    now = time.time()
    entry = cache.get(key)
    if entry is not None:
        age = now - entry["computed_at"]
        if age < settings.ROUTE_MIN_SECONDS:
            return entry["route"]
        on_route = (
            distance_from_route_meters(
                decode_polyline(entry["route"]["polyline"], entry["route"]["polyline_precision"]), origin
            )
            <= settings.ROUTE_OFF_ROUTE_METERS
        )
        if on_route and age < settings.ROUTE_REFRESH_SECONDS:
            return entry["route"]
    route = compute_route(origin=origin, destination=destination)
    cache.set(key, {"route": route, "computed_at": now}, settings.ROUTE_REFRESH_SECONDS * 4)
    return route

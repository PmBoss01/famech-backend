from unittest.mock import MagicMock, patch

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from service_requests import routing
from service_requests.models import Job, Request
from service_requests.services import accept_job, create_offers
from users.models import CustomUser, Role

LAT, LON = 5.6037, -0.1870


def encode_polyline(points, precision=5):
    """Google's encoded polyline format, to build realistic routes in tests."""
    factor = 10**precision
    out, last = [], (0, 0)
    for lat, lon in points:
        cur = (round(lat * factor), round(lon * factor))
        for delta in (cur[0] - last[0], cur[1] - last[1]):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        last = cur
    return "".join(out)


# A straight road from near the provider to the customer.
ROAD = [(LAT + 0.009, LON), (LAT + 0.0045, LON), (LAT, LON)]
ORS_REPLY = {"routes": [{"summary": {"distance": 3150.4, "duration": 411.6}, "geometry": encode_polyline(ROAD)}]}
VALHALLA_REPLY = {
    "trip": {"summary": {"time": 412, "length": 3.15}, "legs": [{"shape": encode_polyline(ROAD, precision=6)}]}
}


def reply(payload=None, error=None):
    response = MagicMock()
    response.json.return_value = payload if payload is not None else ORS_REPLY
    if error:
        response.raise_for_status.side_effect = error
    return response


ROUTING = dict(
    ROUTING_PROVIDER="openrouteservice",
    OPENROUTESERVICE_API_KEY="test-key",
    VALHALLA_URL="",
    ROUTE_TIME_FACTOR=1.0,
    ROUTE_OFF_ROUTE_METERS=150,
    ROUTE_REFRESH_SECONDS=300,
    ROUTE_MIN_SECONDS=20,
)


class RouteGeometryTests(SimpleTestCase):
    def test_polyline_round_trips_at_both_precisions(self):
        for precision in (5, 6):
            decoded = routing.decode_polyline(encode_polyline(ROAD, precision), precision)
            self.assertEqual(len(decoded), 3)
            for (a_lat, a_lon), (b_lat, b_lon) in zip(ROAD, decoded):
                self.assertAlmostEqual(a_lat, b_lat, places=precision - 1)
                self.assertAlmostEqual(a_lon, b_lon, places=precision - 1)

    def test_decodes_googles_documented_example(self):
        self.assertEqual(
            routing.decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@"),
            [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)],
        )

    def test_distance_from_route(self):
        on = routing.distance_from_route_meters(ROAD, (LAT + 0.003, LON))
        side = routing.distance_from_route_meters(ROAD, (LAT + 0.003, LON + 0.001))  # ~110 m east
        self.assertLess(on, 1)
        self.assertTrue(100 < side < 120)


@override_settings(**ROUTING)
class JobRouteTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        self.stranger = CustomUser.objects.create_user(username="stranger", password="x", role=Role.OWNER)
        self.mechanic = CustomUser.objects.create_user(username="mech", password="x", role=Role.MECHANIC)
        MechanicProfile.objects.create(
            user=self.mechanic,
            business_name="mech",
            latitude=LAT + 0.01,
            longitude=LON,
            service_radius_km=20,
            is_verified=True,
            is_available=True,
        )
        self.request_obj = Request.objects.create(owner=self.owner, description="x", latitude=LAT, longitude=LON)
        create_offers(self.request_obj)
        self.job = Job.objects.get(request=self.request_obj, mechanic=self.mechanic)
        self.url = f"/api/v1/requests/jobs/{self.job.id}/route/"
        self.clock = [10_000.0]
        patcher = patch("service_requests.routing.time.time", side_effect=lambda: self.clock[0])
        patcher.start()
        self.addCleanup(patcher.stop)

    def accept_and_locate(self, lat=LAT + 0.009, lon=LON):
        accept_job(self.job)
        self.move_provider(lat, lon)

    def move_provider(self, lat, lon):
        self.job.refresh_from_db()
        self.job.provider_latitude = lat
        self.job.provider_longitude = lon
        self.job.save(update_fields=["provider_latitude", "provider_longitude"])

    # -- who can read it and what they get ---------------------------------

    @patch("service_requests.routing.requests.post")
    def test_owner_gets_the_road_route_and_eta(self, post):
        post.return_value = reply()
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["duration_seconds"], 412)
        self.assertEqual(response.data["distance_meters"], 3150)
        self.assertEqual(response.data["polyline"], ORS_REPLY["routes"][0]["geometry"])
        self.assertEqual(response.data["polyline_precision"], 5)
        sent = post.call_args.kwargs
        self.assertEqual(sent["headers"]["Authorization"], "test-key")
        # OpenRouteService wants [longitude, latitude].
        self.assertEqual(sent["json"]["coordinates"][1], [LON, LAT])

    @patch("service_requests.routing.requests.post")
    def test_provider_can_read_the_same_route(self, post):
        post.return_value = reply()
        self.accept_and_locate()
        self.client.force_authenticate(self.mechanic)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    @patch("service_requests.routing.requests.post")
    def test_someone_else_cannot_read_it(self, post):
        post.return_value = reply()
        self.accept_and_locate()
        self.client.force_authenticate(self.stranger)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    @override_settings(ROUTE_TIME_FACTOR=1.5)
    @patch("service_requests.routing.requests.post")
    def test_time_factor_scales_the_eta(self, post):
        post.return_value = reply()
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url).data["duration_seconds"], 618)  # 412 * 1.5

    @override_settings(ROUTING_PROVIDER="valhalla", VALHALLA_URL="http://valhalla.local:8002/")
    @patch("service_requests.routing.requests.post")
    def test_valhalla_provider(self, post):
        post.return_value = reply(VALHALLA_REPLY)
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(post.call_args.args[0], "http://valhalla.local:8002/route")
        self.assertEqual(response.data["polyline_precision"], 6)
        self.assertEqual(response.data["duration_seconds"], 412)
        self.assertEqual(response.data["distance_meters"], 3150)

    # -- not planning more often than needed -------------------------------

    @patch("service_requests.routing.requests.post")
    def test_a_route_is_reused_while_the_provider_stays_on_it(self, post):
        post.return_value = reply()
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        self.client.get(self.url)
        for minute in range(1, 5):  # four minutes of polling, moving down the road
            self.clock[0] += 60
            self.move_provider(LAT + 0.009 - 0.0015 * minute, LON)
            self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(post.call_count, 1)

    @patch("service_requests.routing.requests.post")
    def test_driving_off_the_route_plans_a_new_one(self, post):
        post.return_value = reply()
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        self.client.get(self.url)
        self.clock[0] += 60
        self.move_provider(LAT + 0.009, LON + 0.02)  # ~2 km off the road
        self.client.get(self.url)
        self.assertEqual(post.call_count, 2)

    @patch("service_requests.routing.requests.post")
    def test_gps_jitter_cannot_cause_a_burst_of_requests(self, post):
        post.return_value = reply()
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        self.client.get(self.url)
        self.clock[0] += 5  # only 5 s later, and far off the road
        self.move_provider(LAT + 0.009, LON + 0.02)
        self.client.get(self.url)
        self.assertEqual(post.call_count, 1)

    @patch("service_requests.routing.requests.post")
    def test_an_old_route_is_refreshed_even_when_on_the_road(self, post):
        post.return_value = reply()
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        self.client.get(self.url)
        self.clock[0] += 400  # older than ROUTE_REFRESH_SECONDS
        self.client.get(self.url)
        self.assertEqual(post.call_count, 2)

    # -- when there is no route --------------------------------------------

    def test_a_job_that_isnt_accepted_has_no_route(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 400)

    def test_no_location_yet_is_a_conflict_not_an_error(self):
        accept_job(self.job)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 409)

    @override_settings(OPENROUTESERVICE_API_KEY="")
    def test_without_a_key_routing_reports_unavailable(self):
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 503)

    @patch("service_requests.routing.requests.post")
    def test_the_service_failing_reports_unavailable(self, post):
        post.return_value = reply(error=requests.HTTPError("quota"))
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 503)

    @patch("service_requests.routing.requests.post")
    def test_no_road_between_the_points_reports_unavailable(self, post):
        post.return_value = reply({"routes": []})
        self.accept_and_locate()
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 503)

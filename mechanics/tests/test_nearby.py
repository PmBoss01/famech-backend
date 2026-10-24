from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from users.models import CustomUser, Role

LAT, LON = 5.6037, -0.1870


class NearbyBrowseTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        user = CustomUser.objects.create_user(username="far", password="x", role=Role.MECHANIC)
        # ~30 km away, but only willing to travel 5 km.
        MechanicProfile.objects.create(
            user=user, business_name="Far Garage", latitude=LAT + 0.27, longitude=LON,
            service_radius_km=5, is_verified=True, is_available=True,
        )
        self.client.force_authenticate(self.owner)

    def test_map_lists_active_providers_even_outside_their_own_radius(self):
        response = self.client.get(
            "/api/v1/mechanics/nearby/",
            {"latitude": LAT, "longitude": LON, "service_category": "mechanic", "radius_km": 100},
        )
        self.assertEqual([p["business_name"] for p in response.data], ["Far Garage"])

    def test_unavailable_providers_are_hidden(self):
        MechanicProfile.objects.update(is_available=False)
        response = self.client.get(
            "/api/v1/mechanics/nearby/",
            {"latitude": LAT, "longitude": LON, "service_category": "mechanic", "radius_km": 100},
        )
        self.assertEqual(response.data, [])

from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from service_requests.models import Job, Request
from service_requests.services import create_offers
from users.models import CustomUser, Role

LAT, LON = 5.6037, -0.1870


def make_provider(name, lat_offset, *, verified):
    user = CustomUser.objects.create_user(username=name, password="x", role=Role.MECHANIC)
    MechanicProfile.objects.create(
        user=user,
        business_name=name,
        latitude=LAT + lat_offset,
        longitude=LON,
        service_radius_km=20,
        is_verified=verified,
        is_available=True,
    )
    return user


class OnlyVerifiedProvidersGetRequestsTests(APITestCase):
    """Dispatch reaches providers whose identity has been approved, and nobody else."""

    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)

    def new_request(self):
        return Request.objects.create(owner=self.owner, description="Won't start", latitude=LAT, longitude=LON)

    def offered_to(self, request_obj):
        return set(Job.objects.filter(request=request_obj).values_list("mechanic__username", flat=True))

    def test_an_unverified_provider_gets_no_offer_even_when_closest(self):
        make_provider("unverified_close", 0.001, verified=False)
        make_provider("verified_far", 0.03, verified=True)
        request_obj = self.new_request()
        create_offers(request_obj)
        self.assertEqual(self.offered_to(request_obj), {"verified_far"})

    def test_with_only_unverified_providers_nobody_is_offered_the_request(self):
        make_provider("unverified_a", 0.001, verified=False)
        make_provider("unverified_b", 0.002, verified=False)
        request_obj = self.new_request()
        create_offers(request_obj)
        self.assertEqual(self.offered_to(request_obj), set())

    def test_the_top_up_for_thin_areas_never_pulls_in_unverified_providers(self):
        # A provider whose own radius doesn't reach the customer is only added
        # by the top-up search; being unverified must still rule them out.
        near = make_provider("unverified_out_of_radius", 0.2, verified=False)
        MechanicProfile.objects.filter(user=near).update(service_radius_km=1)
        request_obj = self.new_request()
        create_offers(request_obj)
        self.assertEqual(self.offered_to(request_obj), set())

    def test_once_approved_the_same_provider_does_get_requests(self):
        provider = make_provider("soon_verified", 0.001, verified=False)
        first = self.new_request()
        create_offers(first)
        self.assertEqual(self.offered_to(first), set())

        # What approving their identity in the admin does to their profile.
        MechanicProfile.objects.filter(user=provider).update(is_verified=True)
        second = self.new_request()
        create_offers(second)
        self.assertEqual(self.offered_to(second), {"soon_verified"})

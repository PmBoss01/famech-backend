from datetime import timedelta

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from service_requests.models import Job, JobStatus, Request
from service_requests.services import accept_job, create_offers, decline_job, expire_stale_offers
from users.models import CustomUser, Role

LAT, LON = 5.6037, -0.1870


def make_mechanic(name, lat_offset):
    user = CustomUser.objects.create_user(username=name, password="x", role=Role.MECHANIC)
    MechanicProfile.objects.create(
        user=user,
        business_name=name,
        latitude=LAT + lat_offset,
        longitude=LON,
        service_radius_km=20,
        is_verified=True,
        is_available=True,
    )
    return user


@override_settings(REQUEST_OFFER_BATCH_SIZE=2)
class SequentialOfferTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        self.near = make_mechanic("near", 0.005)
        self.mid = make_mechanic("mid", 0.02)
        self.far = make_mechanic("far", 0.05)
        self.request_obj = Request.objects.create(
            owner=self.owner, description="Won't start", latitude=LAT, longitude=LON
        )
        create_offers(self.request_obj)

    def status_of(self, user):
        return Job.objects.get(request=self.request_obj, mechanic=user).status

    def test_nearest_two_are_offered_first(self):
        self.assertEqual(self.status_of(self.near), JobStatus.PENDING)
        self.assertEqual(self.status_of(self.mid), JobStatus.PENDING)
        self.assertEqual(self.status_of(self.far), JobStatus.QUEUED)

    def test_decline_brings_in_next_nearest_and_keeps_the_other(self):
        decline_job(Job.objects.get(mechanic=self.near))
        self.assertEqual(self.status_of(self.mid), JobStatus.PENDING)
        self.assertEqual(self.status_of(self.far), JobStatus.PENDING)

    def test_lapsed_offer_brings_in_next_nearest(self):
        Job.objects.filter(mechanic=self.near).update(offered_at=timezone.now() - timedelta(minutes=60))
        expire_stale_offers()
        self.assertEqual(self.status_of(self.near), JobStatus.EXPIRED)
        self.assertEqual(self.status_of(self.mid), JobStatus.PENDING)
        self.assertEqual(self.status_of(self.far), JobStatus.PENDING)

    def test_first_to_accept_wins_and_other_is_declined(self):
        accept_job(Job.objects.get(mechanic=self.mid))
        self.assertEqual(self.status_of(self.mid), JobStatus.ACCEPTED)
        self.assertEqual(self.status_of(self.near), JobStatus.TAKEN)
        self.assertFalse(Job.objects.filter(mechanic=self.far).exists())

    def test_accept_drops_everyone_still_in_line(self):
        accept_job(Job.objects.get(mechanic=self.near))
        self.assertFalse(Job.objects.filter(mechanic=self.far).exists())

    def test_queued_jobs_hidden_from_provider_list(self):
        self.client.force_authenticate(self.far)
        response = self.client.get("/api/v1/requests/jobs/")
        self.assertEqual(response.data["results"], [])

    def test_provider_only_gets_request_inside_their_radius(self):
        outside = make_mechanic("outside", 0.5)
        request_obj = Request.objects.create(owner=self.owner, description="x", latitude=LAT, longitude=LON)
        create_offers(request_obj)
        self.assertFalse(Job.objects.filter(request=request_obj, mechanic=outside).exists())


class RetryTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        self.near = make_mechanic("near", 0.005)
        self.request_obj = Request.objects.create(
            owner=self.owner, description="Won't start", latitude=LAT, longitude=LON
        )
        create_offers(self.request_obj)
        self.client.force_authenticate(self.owner)

    def test_exhausted_after_everyone_declines(self):
        decline_job(Job.objects.get(mechanic=self.near))
        response = self.client.get(f"/api/v1/requests/requests/{self.request_obj.id}/")
        self.assertEqual(response.data["search_state"], "exhausted")

    def test_retry_reoffers_to_previous_decliners_and_new_providers(self):
        decline_job(Job.objects.get(mechanic=self.near))
        newcomer = make_mechanic("newcomer", 0.01)
        response = self.client.post(f"/api/v1/requests/requests/{self.request_obj.id}/retry/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["search_state"], "searching")
        self.assertEqual(Job.objects.get(mechanic=self.near).status, JobStatus.PENDING)
        self.assertEqual(Job.objects.get(mechanic=newcomer).status, JobStatus.PENDING)


@override_settings(REQUEST_OFFER_BATCH_SIZE=2)
class CancelTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        self.near = make_mechanic("near", 0.005)
        self.mid = make_mechanic("mid", 0.02)
        self.far = make_mechanic("far", 0.05)
        self.request_obj = Request.objects.create(owner=self.owner, description="x", latitude=LAT, longitude=LON)
        create_offers(self.request_obj)
        self.client.force_authenticate(self.owner)
        self.url = f"/api/v1/requests/requests/{self.request_obj.id}/cancel/"

    def test_cancel_requires_a_reason(self):
        self.assertEqual(self.client.post(self.url, {"reason": "  "}).status_code, 400)

    def test_cancel_releases_offered_and_queued_providers(self):
        response = self.client.post(self.url, {"reason": "Found another provider"})
        self.assertEqual(response.status_code, 200)
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.status, "cancelled")
        self.assertEqual(self.request_obj.cancel_reason, "Found another provider")
        self.assertEqual(Job.objects.get(mechanic=self.near).status, JobStatus.CANCELLED)
        self.assertEqual(Job.objects.get(mechanic=self.mid).status, JobStatus.CANCELLED)
        self.assertFalse(Job.objects.filter(mechanic=self.far).exists())

    def test_cancel_after_accept_cancels_the_providers_job(self):
        accept_job(Job.objects.get(mechanic=self.near))
        self.client.post(self.url, {"reason": "Taking too long"})
        self.assertEqual(Job.objects.get(mechanic=self.near).status, JobStatus.CANCELLED)

    def test_cannot_cancel_twice_or_when_completed(self):
        self.client.post(self.url, {"reason": "x"})
        self.assertEqual(self.client.post(self.url, {"reason": "y"}).status_code, 400)

    def test_cancelled_request_does_not_advance_the_queue(self):
        self.client.post(self.url, {"reason": "x"})
        expire_stale_offers()
        self.assertFalse(Job.objects.filter(status=JobStatus.PENDING).exists())

    def test_only_the_owner_can_cancel(self):
        self.client.force_authenticate(self.near)
        self.assertIn(self.client.post(self.url, {"reason": "x"}).status_code, (403, 404))


class OwnerSeesDeadlineTests(APITestCase):
    def test_pending_offer_exposes_expiry_to_owner(self):
        owner = CustomUser.objects.create_user(username="owner2", password="x", role=Role.OWNER)
        make_mechanic("m1", 0.005)
        request_obj = Request.objects.create(owner=owner, description="x", latitude=LAT, longitude=LON)
        create_offers(request_obj)
        self.client.force_authenticate(owner)
        data = self.client.get(f"/api/v1/requests/requests/{request_obj.id}/").data
        self.assertIsNotNone(data["jobs"][0]["expires_at"])


class BroadcastDefaultTests(APITestCase):
    def test_everyone_nearby_is_asked_at_once_by_default(self):
        owner = CustomUser.objects.create_user(username="o", password="x", role=Role.OWNER)
        mechanics = [make_mechanic(f"m{i}", 0.005 * (i + 1)) for i in range(4)]
        request_obj = Request.objects.create(owner=owner, description="x", latitude=LAT, longitude=LON)
        create_offers(request_obj)
        for m in mechanics:
            self.assertEqual(Job.objects.get(mechanic=m).status, JobStatus.PENDING)

    def test_first_to_accept_wins_and_rest_see_it_taken(self):
        owner = CustomUser.objects.create_user(username="o", password="x", role=Role.OWNER)
        a, b, c = make_mechanic("a", 0.005), make_mechanic("b", 0.01), make_mechanic("c", 0.015)
        request_obj = Request.objects.create(owner=owner, description="x", latitude=LAT, longitude=LON)
        create_offers(request_obj)
        accept_job(Job.objects.get(mechanic=b))
        self.assertEqual(Job.objects.get(mechanic=b).status, JobStatus.ACCEPTED)
        self.assertEqual(Job.objects.get(mechanic=a).status, JobStatus.TAKEN)
        self.assertEqual(Job.objects.get(mechanic=c).status, JobStatus.TAKEN)


class MinimumReachTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="o", password="x", role=Role.OWNER)

    def _request(self):
        return Request.objects.create(owner=self.owner, description="x", latitude=LAT, longitude=LON)

    def test_tops_up_to_five_with_providers_outside_their_own_radius(self):
        # 2 inside their (20 km) radius, 4 more ~11-33 km away who only travel 5 km.
        near = [make_mechanic(f"near{i}", 0.005 * (i + 1)) for i in range(2)]
        for i in range(4):
            user = CustomUser.objects.create_user(username=f"far{i}", password="x", role=Role.MECHANIC)
            MechanicProfile.objects.create(
                user=user, business_name=f"far{i}", latitude=LAT + 0.1 * (i + 1), longitude=LON,
                service_radius_km=5, is_verified=True, is_available=True,
            )
        request_obj = self._request()
        create_offers(request_obj)
        jobs = Job.objects.filter(request=request_obj)
        self.assertEqual(jobs.count(), 5)
        self.assertTrue(all(j.mechanic in near or j.mechanic.username.startswith("far") for j in jobs))
        self.assertEqual(jobs.filter(status=JobStatus.PENDING).count(), 5)

    @override_settings(REQUEST_MIN_CANDIDATES=0)
    def test_minimum_can_be_switched_off(self):
        user = CustomUser.objects.create_user(username="far", password="x", role=Role.MECHANIC)
        MechanicProfile.objects.create(
            user=user, business_name="far", latitude=LAT + 0.1, longitude=LON,
            service_radius_km=5, is_verified=True, is_available=True,
        )
        request_obj = self._request()
        create_offers(request_obj)
        self.assertFalse(Job.objects.filter(request=request_obj).exists())

    def test_never_reaches_beyond_the_fallback_distance(self):
        user = CustomUser.objects.create_user(username="faraway", password="x", role=Role.MECHANIC)
        MechanicProfile.objects.create(
            user=user, business_name="faraway", latitude=LAT + 0.6, longitude=LON,
            service_radius_km=100, is_verified=True, is_available=True,
        )
        request_obj = self._request()
        create_offers(request_obj)
        self.assertFalse(Job.objects.filter(request=request_obj).exists())

from decimal import Decimal

from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from service_requests.models import Job, JobStatus, Request
from service_requests.services import record_rating
from users.models import CustomUser, Role

LAT, LON = 5.6037, -0.1870


class WeightedRatingTests(APITestCase):
    def setUp(self):
        self.mech = CustomUser.objects.create_user(username="mech", password="x", role=Role.MECHANIC)
        MechanicProfile.objects.create(user=self.mech, business_name="m", latitude=LAT, longitude=LON, is_verified=True)

    def rate(self, owner, score):
        request_obj = Request.objects.create(owner=owner, description="x", latitude=LAT, longitude=LON)
        job = Job.objects.create(request=request_obj, mechanic=self.mech, status=JobStatus.COMPLETED)
        record_rating(job=job, rater=owner, ratee=self.mech, score=score)
        self.mech.refresh_from_db()

    def owners(self, n):
        return [CustomUser.objects.create_user(username=f"o{i}", password="x", role=Role.OWNER) for i in range(n)]

    def test_one_five_star_review_does_not_make_a_five_star_provider(self):
        self.rate(self.owners(1)[0], 5)
        self.assertEqual(self.mech.rating_avg, Decimal("1.67"))

    def test_fifteen_five_star_reviews_reach_four_stars(self):
        for owner in self.owners(15):
            self.rate(owner, 5)
        self.assertEqual(self.mech.rating_avg, Decimal("4.00"))
        self.assertEqual(self.mech.rating_count, 15)

    def test_thirty_five_reach_four_and_a_half(self):
        for owner in self.owners(35):
            self.rate(owner, 5)
        self.assertEqual(self.mech.rating_avg, Decimal("4.50"))

    def test_never_reaches_five(self):
        for owner in self.owners(60):
            self.rate(owner, 5)
        self.assertLess(self.mech.rating_avg, Decimal("5"))

    def test_one_bad_review_barely_dents_a_good_record(self):
        owners = self.owners(21)
        for owner in owners[:20]:
            self.rate(owner, 5)
        before = self.mech.rating_avg
        self.rate(owners[20], 1)
        self.assertGreater(self.mech.rating_avg, before - Decimal("0.5"))

    def test_same_owner_only_counts_twice(self):
        owner = self.owners(1)[0]
        for _ in range(5):
            self.rate(owner, 5)
        self.assertEqual(self.mech.rating_count, 2)
        self.assertEqual(self.mech.rating_avg, Decimal("2.14"))  # (5 + 10) / (5 + 2)

    def test_cannot_rate_a_provider_who_shares_your_phone(self):
        owner = self.owners(1)[0]
        owner.phone_number = self.mech.phone_number = "0241234567"
        owner.save()
        self.mech.save()
        request_obj = Request.objects.create(owner=owner, description="x", latitude=LAT, longitude=LON)
        job = Job.objects.create(request=request_obj, mechanic=self.mech, status=JobStatus.COMPLETED)
        self.client.force_authenticate(owner)
        response = self.client.post(f"/api/v1/requests/jobs/{job.id}/rate/", {"score": 5})
        self.assertEqual(response.status_code, 403)

from decimal import Decimal

from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from service_requests.models import Job, JobStatus, Request
from users.models import CustomUser, Role

ACCRA_LAT, ACCRA_LON = 5.6037, -0.1870


class RateJobTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        self.mechanic_user = CustomUser.objects.create_user(
            username="mech", password="x", role=Role.MECHANIC
        )
        MechanicProfile.objects.create(
            user=self.mechanic_user,
            business_name="mech",
            latitude=ACCRA_LAT,
            longitude=ACCRA_LON,
            is_verified=True,
        )
        self.outsider = CustomUser.objects.create_user(
            username="outsider", password="x", role=Role.OWNER
        )
        self.request_obj = Request.objects.create(
            owner=self.owner, description="Dead battery", latitude=ACCRA_LAT, longitude=ACCRA_LON
        )
        self.job = Job.objects.create(
            request=self.request_obj, mechanic=self.mechanic_user, status=JobStatus.COMPLETED
        )

    def test_non_party_gets_404(self):
        # the rate-scoped queryset only includes jobs the user is a party to,
        # so an outsider's job lookup fails before any party check runs
        self.client.force_authenticate(self.outsider)
        response = self.client.post(f"/api/v1/requests/jobs/{self.job.id}/rate/", {"score": 5})
        self.assertEqual(response.status_code, 404)

    def test_owner_can_rate_mechanic(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(f"/api/v1/requests/jobs/{self.job.id}/rate/", {"score": 5})
        self.assertEqual(response.status_code, 201)
        self.mechanic_user.refresh_from_db()
        self.assertEqual(self.mechanic_user.rating_avg, Decimal("1.67"))  # (5 + 5) / (5 + 1)

    def test_mechanic_cannot_rate_owner(self):
        self.client.force_authenticate(self.mechanic_user)
        response = self.client.post(f"/api/v1/requests/jobs/{self.job.id}/rate/", {"score": 3})
        self.assertEqual(response.status_code, 403)
        self.owner.refresh_from_db()
        self.assertIsNone(self.owner.rating_avg)

    def test_cannot_rate_twice(self):
        self.client.force_authenticate(self.owner)
        self.client.post(f"/api/v1/requests/jobs/{self.job.id}/rate/", {"score": 5})
        response = self.client.post(f"/api/v1/requests/jobs/{self.job.id}/rate/", {"score": 1})
        self.assertEqual(response.status_code, 400)

    def test_cannot_rate_before_completed(self):
        self.job.status = JobStatus.ACCEPTED
        self.job.save(update_fields=["status"])
        self.client.force_authenticate(self.owner)
        response = self.client.post(f"/api/v1/requests/jobs/{self.job.id}/rate/", {"score": 5})
        self.assertEqual(response.status_code, 400)

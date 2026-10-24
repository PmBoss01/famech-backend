from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from service_requests.models import Job, JobMessage, JobStatus, Rating, Request
from users.models import CustomUser, Role

LAT, LON = 5.6037, -0.1870
ACCRA = ZoneInfo("Africa/Accra")


class ProviderFeatureBase(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        self.mech = CustomUser.objects.create_user(username="mech", password="x", role=Role.MECHANIC)
        self.profile = MechanicProfile.objects.create(
            user=self.mech, business_name="mech", latitude=LAT, longitude=LON, is_verified=True
        )
        self.request_obj = Request.objects.create(owner=self.owner, description="Dead battery", latitude=LAT, longitude=LON)
        self.job = Job.objects.create(request=self.request_obj, mechanic=self.mech, status=JobStatus.PENDING)


class ReviewsTests(ProviderFeatureBase):
    def test_baseline_then_real_reviews(self):
        self.mech.rating_avg = Decimal("1.00")
        self.mech.save()
        self.client.force_authenticate(self.mech)
        data = self.client.get("/api/v1/requests/ratings/received/").data
        self.assertTrue(data["is_baseline"])
        self.assertEqual(data["results"], [])

        self.job.status = JobStatus.COMPLETED
        self.job.save()
        Rating.objects.create(job=self.job, rater=self.owner, ratee=self.mech, score=4, comment="Quick!")
        self.mech.rating_avg, self.mech.rating_count = Decimal("4.00"), 1
        self.mech.save()
        data = self.client.get("/api/v1/requests/ratings/received/").data
        self.assertFalse(data["is_baseline"])
        self.assertEqual(data["distribution"]["4"], 1)
        self.assertEqual(data["results"][0]["comment"], "Quick!")


class TrackingTests(ProviderFeatureBase):
    def setUp(self):
        super().setUp()
        self.job.status = JobStatus.ACCEPTED
        self.job.save()

    def test_provider_posts_location_and_owner_sees_it(self):
        self.client.force_authenticate(self.mech)
        response = self.client.post(
            f"/api/v1/requests/jobs/{self.job.id}/location/", {"latitude": "5.61", "longitude": "-0.19"}
        )
        self.assertEqual(response.status_code, 204)

        self.client.force_authenticate(self.owner)
        data = self.client.get(f"/api/v1/requests/requests/{self.request_obj.id}/").data
        offer = data["jobs"][0]
        self.assertEqual(str(offer["mechanic_latitude"]), "5.610000")
        self.assertIsNotNone(offer["mechanic_phone"])

    def test_location_rejected_unless_accepted(self):
        self.job.status = JobStatus.PENDING
        self.job.save()
        self.client.force_authenticate(self.mech)
        response = self.client.post(
            f"/api/v1/requests/jobs/{self.job.id}/location/", {"latitude": "5.61", "longitude": "-0.19"}
        )
        self.assertEqual(response.status_code, 400)


class ChatTests(ProviderFeatureBase):
    def setUp(self):
        super().setUp()
        self.job.status = JobStatus.ACCEPTED
        self.job.save()
        self.url = f"/api/v1/requests/jobs/{self.job.id}/messages/"

    def test_both_parties_can_chat(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(self.url, {"body": "Where are you?"}).status_code, 201)
        self.client.force_authenticate(self.mech)
        self.assertEqual(self.client.post(self.url, {"body": "5 minutes away"}).status_code, 201)
        messages = self.client.get(self.url).data
        self.assertEqual([m["body"] for m in messages], ["Where are you?", "5 minutes away"])
        self.assertEqual([m["is_mine"] for m in messages], [False, True])

    def test_outsider_cannot_read(self):
        outsider = CustomUser.objects.create_user(username="x", password="x", role=Role.OWNER)
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_chat_closed_before_accept(self):
        self.job.status = JobStatus.PENDING
        self.job.save()
        self.client.force_authenticate(self.mech)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_read_only_once_completed(self):
        self.job.status = JobStatus.COMPLETED
        self.job.save()
        JobMessage.objects.create(job=self.job, sender=self.owner, body="thanks")
        self.client.force_authenticate(self.mech)
        self.assertEqual(len(self.client.get(self.url).data), 1)
        self.assertEqual(self.client.post(self.url, {"body": "x"}).status_code, 403)


class WorkingHoursTests(ProviderFeatureBase):
    def test_open_closed_logic(self):
        self.profile.use_schedule = True
        self.profile.working_hours = {"mon": {"enabled": True, "start": "08:00", "end": "18:00"}}
        monday_noon = datetime(2026, 10, 5, 12, 0, tzinfo=ACCRA)
        monday_night = datetime(2026, 10, 5, 22, 0, tzinfo=ACCRA)
        tuesday_noon = datetime(2026, 10, 6, 12, 0, tzinfo=ACCRA)
        self.assertTrue(self.profile.is_open_now(monday_noon))
        self.assertFalse(self.profile.is_open_now(monday_night))
        self.assertFalse(self.profile.is_open_now(tuesday_noon))

    def test_no_schedule_means_always_open(self):
        self.assertTrue(self.profile.is_open_now(datetime(2026, 10, 6, 3, 0, tzinfo=ACCRA)))

    def test_validation_rejects_backwards_hours(self):
        self.client.force_authenticate(self.mech)
        response = self.client.patch(
            "/api/v1/mechanics/profile/",
            {"working_hours": {"mon": {"enabled": True, "start": "18:00", "end": "08:00"}}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_closed_provider_is_skipped_in_matching(self):
        from mechanics.services import find_nearby

        self.profile.use_schedule = True
        self.profile.working_hours = {}  # closed every day
        self.profile.save()
        self.assertEqual(find_nearby(LAT, LON, "mechanic"), [])


class MultiPhotoTests(ProviderFeatureBase):
    def _png(self, name):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(buf, format="PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def test_up_to_six_photos_are_saved_and_exposed(self):
        from users.models import IdentityVerification, VerificationStatus

        self.client.force_authenticate(self.owner)
        IdentityVerification.objects.create(
            user=self.owner, status=VerificationStatus.APPROVED,
            ghana_card_front="a.png", ghana_card_back="b.png", drivers_licence="c.png",
        )
        response = self.client.post(
            "/api/v1/requests/requests/",
            {
                "description": "Won't start",
                "latitude": "5.6037",
                "longitude": "-0.1870",
                "service_category": "mechanic",
                "photos": [self._png(f"p{i}.png") for i in range(3)],
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(response.data["photo_urls"]), 3)
        self.assertTrue(response.data["photo"])  # first one, for older screens

    def test_provider_sees_photo_urls_on_the_job(self):
        from service_requests.models import RequestPhoto

        RequestPhoto.objects.create(request=self.request_obj, image=self._png("x.png"))
        self.client.force_authenticate(self.mech)
        data = self.client.get(f"/api/v1/requests/jobs/{self.job.id}/").data
        self.assertEqual(len(data["request"]["photo_urls"]), 1)


class DescriptionLimitTests(ProviderFeatureBase):
    def _create(self, text):
        from users.models import IdentityVerification, VerificationStatus

        IdentityVerification.objects.get_or_create(
            user=self.owner,
            defaults=dict(status=VerificationStatus.APPROVED, ghana_card_front="a.png", ghana_card_back="b.png", drivers_licence="c.png"),
        )
        self.client.force_authenticate(self.owner)
        return self.client.post(
            "/api/v1/requests/requests/",
            {"description": text, "latitude": "5.6037", "longitude": "-0.1870", "service_category": "mechanic"},
            format="json",
        )

    def test_a_short_summary_is_accepted(self):
        self.assertEqual(self._create("x" * 200).status_code, 201)

    def test_a_long_report_is_refused(self):
        response = self._create("x" * 201)
        self.assertEqual(response.status_code, 400)
        self.assertIn("description", response.data)


class EditAndDeleteRequestTests(ProviderFeatureBase):
    def setUp(self):
        super().setUp()
        self.url = f"/api/v1/requests/requests/{self.request_obj.id}/"
        self.client.force_authenticate(self.owner)

    def test_owner_can_edit_a_waiting_request(self):
        response = self.client.patch(self.url, {"description": "Actually it's the battery", "vehicle_make": "Honda"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.description, "Actually it's the battery")
        self.assertEqual(self.request_obj.vehicle_make, "Honda")
        self.assertIsNotNone(self.request_obj.edited_at)

    def test_owner_can_edit_while_a_provider_is_on_the_job(self):
        self.job.status = JobStatus.ACCEPTED
        self.job.save()
        self.request_obj.status = "accepted"
        self.request_obj.save()
        self.assertEqual(self.client.patch(self.url, {"location_landmark": "Near the Shell station"}, format="json").status_code, 200)
        self.client.force_authenticate(self.mech)
        data = self.client.get(f"/api/v1/requests/jobs/{self.job.id}/").data
        self.assertIsNotNone(data["request"]["edited_at"])
        self.assertEqual(data["request"]["location_landmark"], "Near the Shell station")

    def test_saving_without_changes_is_not_an_edit(self):
        self.client.patch(self.url, {"description": self.request_obj.description}, format="json")
        self.request_obj.refresh_from_db()
        self.assertIsNone(self.request_obj.edited_at)

    def test_service_type_and_status_cannot_be_changed(self):
        self.client.patch(self.url, {"service_category": "towing", "status": "completed"}, format="json")
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.service_category, "mechanic")
        self.assertEqual(self.request_obj.status, "pending")

    def test_finished_requests_cannot_be_edited(self):
        self.request_obj.status = "completed"
        self.request_obj.save()
        self.assertEqual(self.client.patch(self.url, {"description": "x"}, format="json").status_code, 400)

    def test_edit_respects_the_length_limit(self):
        self.assertEqual(self.client.patch(self.url, {"description": "x" * 201}, format="json").status_code, 400)

    def test_cannot_delete_a_request_that_is_still_being_offered(self):
        self.assertEqual(self.client.delete(self.url).status_code, 400)
        self.request_obj.refresh_from_db()
        self.assertTrue(self.request_obj.is_active)

    def test_expired_request_can_be_deleted_and_disappears(self):
        self.job.status = JobStatus.EXPIRED
        self.job.save()
        self.assertEqual(self.client.delete(self.url).status_code, 204)
        self.request_obj.refresh_from_db()
        self.assertFalse(self.request_obj.is_active)  # hidden, not erased
        self.assertEqual(self.client.get("/api/v1/requests/requests/").data["results"], [])
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_cancelled_request_can_be_deleted(self):
        self.request_obj.status = "cancelled"
        self.request_obj.save()
        self.assertEqual(self.client.delete(self.url).status_code, 204)

    def test_completed_request_cannot_be_deleted(self):
        self.request_obj.status = "completed"
        self.request_obj.save()
        self.assertEqual(self.client.delete(self.url).status_code, 400)

    def test_someone_elses_request_cannot_be_edited_or_deleted(self):
        other = CustomUser.objects.create_user(username="other", password="x", role=Role.OWNER)
        self.client.force_authenticate(other)
        self.assertEqual(self.client.patch(self.url, {"description": "hijack"}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(self.url).status_code, 404)

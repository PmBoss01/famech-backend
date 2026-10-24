from decimal import Decimal

from django.contrib.admin.sites import site
from django.test import RequestFactory
from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from notifications.models import Notification
from platformconfig.admin import PlatformSettingsAdmin, PlatformSettingsForm
from platformconfig.models import CommissionRateChange, PlatformSettings
from service_requests.models import Job, JobStatus, Request
from service_requests.services import finish_job, owed_balance, record_cash_payment
from users.models import CustomUser, Role

LAT, LON = 5.6037, -0.1870


def set_rate(percent, notify=True):
    """Change the rate the way the admin screen does."""
    admin_user = CustomUser.objects.get_or_create(
        username="boss", defaults={"is_staff": True, "is_superuser": True, "role": Role.OWNER}
    )[0]
    obj = PlatformSettings.load()
    form = PlatformSettingsForm(
        {"commission_percent": str(percent), "commission_owed_limit": str(obj.commission_owed_limit), "notify_users": notify},
        instance=obj,
    )
    assert form.is_valid(), form.errors
    request = RequestFactory().post("/")
    request.user = admin_user
    PlatformSettingsAdmin(PlatformSettings, site).save_model(request, form.instance, form, True)


class PlatformSettingsTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        self.mech = CustomUser.objects.create_user(username="mech", password="x", role=Role.MECHANIC)
        MechanicProfile.objects.create(user=self.mech, business_name="m", latitude=LAT, longitude=LON, is_verified=True)

    def accepted_job(self):
        request_obj = Request.objects.create(owner=self.owner, description="x", latitude=LAT, longitude=LON)
        return Job.objects.create(request=request_obj, mechanic=self.mech, status=JobStatus.ACCEPTED)

    def test_starts_from_the_settings_file_default(self):
        self.assertEqual(PlatformSettings.load().commission_percent, Decimal("10"))

    def test_there_is_only_ever_one_row_and_it_cannot_be_deleted(self):
        PlatformSettings.load()
        PlatformSettings(commission_percent=Decimal("5")).save()
        PlatformSettings.load().delete()
        self.assertEqual(PlatformSettings.objects.count(), 1)

    def test_changing_the_rate_applies_to_new_jobs(self):
        set_rate(5)
        job = self.accepted_job()
        finish_job(job, Decimal("200"))
        record_cash_payment(job, self.owner)
        job.refresh_from_db()
        self.assertEqual(job.commission_percent, Decimal("5.00"))
        self.assertEqual(job.commission_amount, Decimal("10.00"))
        self.assertEqual(owed_balance(self.mech), Decimal("10.00"))

    def test_a_job_keeps_the_rate_it_was_finished_at(self):
        job = self.accepted_job()
        finish_job(job, Decimal("200"))  # finished while the rate is 10%
        set_rate(20)  # rate rises before the owner pays
        record_cash_payment(job, self.owner)
        job.refresh_from_db()
        self.assertEqual(job.commission_amount, Decimal("20.00"))  # still 10% of 200

    def test_api_reports_the_live_rate(self):
        set_rate(7.5)
        job = self.accepted_job()
        self.client.force_authenticate(self.mech)
        self.assertEqual(self.client.get(f"/api/v1/requests/jobs/{job.id}/").data["commission_percent"], "7.5")
        self.assertEqual(self.client.get("/api/v1/requests/jobs/earnings/").data["commission_percent"], "7.5")
        self.assertEqual(self.client.get("/api/v1/mechanics/profile/").data["commission_percent"], "7.5")

    def test_change_is_logged_and_everyone_is_notified(self):
        set_rate(15)
        change = CommissionRateChange.objects.get()
        self.assertEqual((change.old_percent, change.new_percent, change.changed_by), (Decimal("10.00"), Decimal("15.00"), "boss"))
        note = Notification.objects.get()
        self.assertIn("increased", note.title)
        self.assertIn("15%", note.body)
        self.assertIn("10%", note.body)
        for user in (self.owner, self.mech):
            self.client.force_authenticate(user)
            self.assertEqual(len(self.client.get("/api/v1/notifications/").data), 1)

    def test_a_decrease_says_decreased(self):
        set_rate(5)
        self.assertIn("decreased", Notification.objects.get().title)

    def test_can_change_quietly(self):
        set_rate(12, notify=False)
        self.assertEqual(Notification.objects.count(), 0)
        self.assertFalse(CommissionRateChange.objects.get().users_notified)

    def test_saving_without_changing_the_rate_does_nothing(self):
        set_rate(10)
        self.assertEqual(CommissionRateChange.objects.count(), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_rate_is_capped(self):
        form = PlatformSettingsForm({"commission_percent": "80", "commission_owed_limit": "50"}, instance=PlatformSettings.load())
        self.assertFalse(form.is_valid())

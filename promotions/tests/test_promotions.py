from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from notifications.models import Notification
from promotions.models import DiscountType, PromoAudience, PromoCode, Redemption
from promotions.services import PromoError, active_redemptions, redeem_code
from service_requests.models import Job, JobStatus, Request
from service_requests.services import finish_job, mark_payment_success, owed_balance, record_cash_payment, start_job_payment
from users.models import CustomUser, Role

LAT, LON = 5.6037, -0.1870


def make_code(code="WELCOME10", **kwargs):
    defaults = dict(
        code=code, discount_type=DiscountType.PERCENT, value=Decimal("50"),
        expires_at=timezone.now() + timedelta(days=7), send_notification=False,
    )
    defaults.update(kwargs)
    return PromoCode.objects.create(**defaults)


class RedeemTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        self.other = CustomUser.objects.create_user(username="other", password="x", role=Role.OWNER)

    def test_redeem_is_case_insensitive_and_stored(self):
        make_code("WELCOME10")
        redemption = redeem_code(self.owner, "  welcome10 ")
        self.assertEqual(redemption.status, "active")

    def test_unknown_expired_and_inactive_codes_are_refused(self):
        make_code("OLD", expires_at=timezone.now() - timedelta(minutes=1))
        make_code("OFF", is_active=False)
        for code, text in (("NOPE", "isn't valid"), ("OLD", "expired"), ("OFF", "isn't valid"), ("", "Enter")):
            with self.assertRaisesMessage(PromoError, text):
                redeem_code(self.owner, code)

    def test_cannot_redeem_twice(self):
        make_code()
        redeem_code(self.owner, "WELCOME10")
        with self.assertRaisesMessage(PromoError, "already redeemed"):
            redeem_code(self.owner, "WELCOME10")

    def test_max_redemptions(self):
        make_code(max_redemptions=1)
        redeem_code(self.owner, "WELCOME10")
        with self.assertRaisesMessage(PromoError, "fully redeemed"):
            redeem_code(self.other, "WELCOME10")

    def test_code_for_one_owner_looks_invalid_to_everyone_else(self):
        make_code("JUSTYOU", audience=PromoAudience.USER, user=self.owner)
        with self.assertRaisesMessage(PromoError, "isn't valid"):
            redeem_code(self.other, "JUSTYOU")
        self.assertEqual(redeem_code(self.owner, "JUSTYOU").status, "active")

    def test_endpoints(self):
        make_code()
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post("/api/v1/promotions/redeem/", {"code": "nope"}).status_code, 400)
        response = self.client.post("/api/v1/promotions/redeem/", {"code": "welcome10"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["code"], "WELCOME10")
        listing = self.client.get("/api/v1/promotions/").data
        self.assertEqual([d["status"] for d in listing], ["active"])

    def test_providers_cannot_use_discounts(self):
        mech = CustomUser.objects.create_user(username="mech", password="x", role=Role.MECHANIC)
        self.client.force_authenticate(mech)
        self.assertEqual(self.client.post("/api/v1/promotions/redeem/", {"code": "X"}).status_code, 403)

    def test_a_redeemed_voucher_expires_with_its_code(self):
        promo = make_code()
        redeem_code(self.owner, "WELCOME10")
        PromoCode.objects.filter(pk=promo.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(Redemption.objects.get().status, "expired")
        self.assertEqual(list(active_redemptions(self.owner)), [])


class NotificationTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)

    def test_admin_notification_carries_the_code(self):
        from django.contrib.admin.sites import site

        promo = make_code("SENDME", send_notification=True)
        site._registry[PromoCode]._notify(promo)
        note = Notification.objects.get()
        self.assertEqual(note.code, "SENDME")
        self.client.force_authenticate(self.owner)
        data = self.client.get("/api/v1/notifications/").data
        self.assertEqual(data[0]["code"], "SENDME")


class DiscountOnCommissionTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER, email="o@x.com")
        self.mech = CustomUser.objects.create_user(username="mech", password="x", role=Role.MECHANIC)
        self.profile = MechanicProfile.objects.create(
            user=self.mech, business_name="m", latitude=LAT, longitude=LON, is_verified=True,
            paystack_subaccount_code="ACCT_1",
        )
        request_obj = Request.objects.create(owner=self.owner, description="x", latitude=LAT, longitude=LON)
        self.job = Job.objects.create(request=request_obj, mechanic=self.mech, status=JobStatus.ACCEPTED)
        finish_job(self.job, Decimal("200"))  # FOMEC's 10% = 20.00
        self.job.refresh_from_db()

    def voucher(self, code="HALF", **kwargs):
        make_code(code, **kwargs)
        return redeem_code(self.owner, code)

    def test_cash_job_with_half_off_commission(self):
        v = self.voucher(value=Decimal("50"))
        record_cash_payment(self.job, self.owner)
        self.job.refresh_from_db()
        self.assertEqual(self.job.settled_amount, Decimal("200.00"))  # owner still pays everything
        self.assertEqual(self.job.discount_amount, Decimal("10.00"))
        self.assertEqual(self.job.commission_amount, Decimal("10.00"))
        self.assertEqual(owed_balance(self.mech), Decimal("10.00"))
        v.refresh_from_db()
        self.assertEqual(v.status, "used")
        self.assertEqual(v.discount_applied, Decimal("10.00"))

    def test_fixed_discount_is_capped_at_the_commission(self):
        self.voucher("BIG", discount_type=DiscountType.FIXED, value=Decimal("500"))
        record_cash_payment(self.job, self.owner)
        self.job.refresh_from_db()
        self.assertEqual(self.job.commission_amount, Decimal("0.00"))
        self.assertEqual(self.job.discount_amount, Decimal("20.00"))

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_x")
    @patch("service_requests.paystack.initialize_transaction", return_value={"authorization_url": "u"})
    def test_in_app_split_keeps_the_owner_price_but_lowers_fomecs_share(self, init):
        self.voucher(value=Decimal("100"))  # commission-free job
        payment, _ = start_job_payment(self.job, self.owner)
        self.assertEqual(init.call_args.kwargs["amount_pesewas"], 20000)
        self.assertEqual(init.call_args.kwargs["transaction_charge_pesewas"], 0)
        mark_payment_success(payment.reference)
        self.job.refresh_from_db()
        self.assertEqual(self.job.discount_amount, Decimal("20.00"))
        self.assertEqual(Redemption.objects.get().status, "used")

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_x")
    @patch("service_requests.paystack.initialize_transaction", return_value={"authorization_url": "u"})
    def test_unpaid_checkout_does_not_use_up_the_voucher(self, init):
        self.voucher()
        start_job_payment(self.job, self.owner)  # started, never paid
        self.assertEqual(Redemption.objects.get().status, "active")

    def test_voucher_is_used_only_once(self):
        self.voucher()
        record_cash_payment(self.job, self.owner)
        # A second finished job gets no discount: the only voucher is spent.
        request2 = Request.objects.create(owner=self.owner, description="y", latitude=LAT, longitude=LON)
        job2 = Job.objects.create(request=request2, mechanic=self.mech, status=JobStatus.ACCEPTED)
        finish_job(job2, Decimal("100"))
        record_cash_payment(job2, self.owner)
        job2.refresh_from_db()
        self.assertEqual(job2.discount_amount, Decimal("0"))
        self.assertEqual(job2.commission_amount, Decimal("10.00"))

    def test_expired_voucher_gives_no_discount(self):
        promo = make_code("SOON")
        redeem_code(self.owner, "SOON")
        PromoCode.objects.filter(pk=promo.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        record_cash_payment(self.job, self.owner)
        self.job.refresh_from_db()
        self.assertEqual(self.job.discount_amount, Decimal("0"))
        self.assertEqual(self.job.commission_amount, Decimal("20.00"))

    def test_owner_sees_a_preview_before_paying(self):
        self.voucher(value=Decimal("50"))
        self.client.force_authenticate(self.owner)
        data = self.client.get(f"/api/v1/requests/requests/{self.job.request_id}/").data
        self.assertEqual(data["jobs"][0]["promo_preview"], {"code": "HALF", "discount": "10.00"})

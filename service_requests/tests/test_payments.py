from decimal import Decimal
from unittest.mock import patch

from django.test import override_settings
from rest_framework.test import APITestCase

from mechanics.models import MechanicProfile
from service_requests.models import CommissionEntry, Job, JobStatus, Payment, PaymentStatus, Request
from service_requests.services import (
    PaymentError,
    commission_for,
    finish_job,
    is_commission_blocked,
    mark_payment_success,
    owed_balance,
    record_cash_payment,
    start_balance_payment,
    start_job_payment,
)
from users.models import CustomUser, Role

LAT, LON = 5.6037, -0.1870


class PaymentBase(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER, email="o@x.com")
        self.mech = CustomUser.objects.create_user(username="mech", password="x", role=Role.MECHANIC)
        self.profile = MechanicProfile.objects.create(
            user=self.mech, business_name="mech", latitude=LAT, longitude=LON, is_verified=True
        )
        self.request_obj = Request.objects.create(owner=self.owner, description="Dead battery", latitude=LAT, longitude=LON)
        self.job = Job.objects.create(request=self.request_obj, mechanic=self.mech, status=JobStatus.ACCEPTED)

    def finished(self, amount="200"):
        finish_job(self.job, Decimal(amount))
        self.job.refresh_from_db()
        return self.job


class CommissionMathTests(PaymentBase):
    def test_ten_percent(self):
        self.assertEqual(commission_for(Decimal("200")), Decimal("20.00"))
        self.assertEqual(commission_for(Decimal("33.33")), Decimal("3.33"))


class AcceptAndFinishTests(PaymentBase):
    def setUp(self):
        super().setUp()
        self.job.status = JobStatus.PENDING
        self.job.save()
        self.client.force_authenticate(self.mech)

    def test_accept_needs_no_price(self):
        response = self.client.post(f"/api/v1/requests/jobs/{self.job.id}/accept/")
        self.assertEqual(response.status_code, 200)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.ACCEPTED)
        self.assertIsNone(self.job.price)

    def test_finish_records_amount_and_awaits_payment(self):
        self.job.status = JobStatus.ACCEPTED
        self.job.save()
        response = self.client.post(f"/api/v1/requests/jobs/{self.job.id}/finish/", {"amount": "150.00"})
        self.assertEqual(response.status_code, 200)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.COMPLETED)
        self.assertEqual(self.job.price, Decimal("150.00"))
        self.assertEqual(self.job.payment_state, "awaiting")

    def test_finish_requires_an_amount(self):
        self.job.status = JobStatus.ACCEPTED
        self.job.save()
        self.assertEqual(self.client.post(f"/api/v1/requests/jobs/{self.job.id}/finish/").status_code, 400)

    def test_provider_over_the_limit_cannot_accept(self):
        CommissionEntry.objects.create(provider=self.mech, amount=Decimal("50"), kind="cash_commission")
        response = self.client.post(f"/api/v1/requests/jobs/{self.job.id}/accept/")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "commission_owed")


class CashPaymentTests(PaymentBase):
    def test_cash_adds_commission_to_what_the_provider_owes(self):
        self.finished("200")
        record_cash_payment(self.job, self.owner)
        self.job.refresh_from_db()
        self.assertEqual(self.job.payment_state, "paid")
        self.assertEqual(self.job.payment_method, "cash")
        self.assertEqual(self.job.commission_amount, Decimal("20.00"))
        self.assertFalse(self.job.amount_disputed)
        self.assertEqual(owed_balance(self.mech), Decimal("20.00"))

    def test_owner_reporting_more_than_provider_flags_it_and_uses_the_higher(self):
        self.finished("200")
        record_cash_payment(self.job, self.owner, Decimal("300"))
        self.job.refresh_from_db()
        self.assertTrue(self.job.amount_disputed)
        self.assertEqual(self.job.settled_amount, Decimal("300.00"))
        self.assertEqual(owed_balance(self.mech), Decimal("30.00"))

    def test_cannot_pay_twice(self):
        self.finished()
        record_cash_payment(self.job, self.owner)
        with self.assertRaises(PaymentError):
            record_cash_payment(self.job, self.owner)

    def test_owner_endpoint(self):
        self.finished("100")
        self.client.force_authenticate(self.owner)
        response = self.client.post(f"/api/v1/requests/requests/{self.request_obj.id}/cash_paid/", {"amount": "100"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(owed_balance(self.mech), Decimal("10.00"))

    def test_blocked_once_the_limit_is_reached(self):
        self.finished("500")
        record_cash_payment(self.job, self.owner)  # 50 owed == limit
        self.assertTrue(is_commission_blocked(self.mech))


@override_settings(PAYSTACK_SECRET_KEY="sk_test_x")
class InAppPaymentTests(PaymentBase):
    def setUp(self):
        super().setUp()
        self.profile.paystack_subaccount_code = "ACCT_123"
        self.profile.save()

    @patch("service_requests.paystack.initialize_transaction")
    def test_split_sends_commission_to_fomec(self, init):
        init.return_value = {"authorization_url": "https://paystack.test/pay"}
        self.finished("200")
        payment, url = start_job_payment(self.job, self.owner)
        self.assertEqual(url, "https://paystack.test/pay")
        kwargs = init.call_args.kwargs
        self.assertEqual(kwargs["amount_pesewas"], 20000)
        self.assertEqual(kwargs["subaccount"], "ACCT_123")
        self.assertEqual(kwargs["transaction_charge_pesewas"], 2000)  # 10% stays with FOMEC
        self.assertEqual(payment.commission, Decimal("20.00"))

    @patch("service_requests.paystack.initialize_transaction")
    def test_owed_balance_is_recouped_from_the_payout(self, init):
        init.return_value = {"authorization_url": "u"}
        CommissionEntry.objects.create(provider=self.mech, amount=Decimal("30"), kind="cash_commission")
        self.finished("200")
        payment, _ = start_job_payment(self.job, self.owner)
        self.assertEqual(payment.recouped, Decimal("30.00"))
        self.assertEqual(init.call_args.kwargs["transaction_charge_pesewas"], 5000)  # 20 + 30

    @patch("service_requests.paystack.initialize_transaction")
    def test_success_marks_job_paid_and_clears_recouped_balance(self, init):
        init.return_value = {"authorization_url": "u"}
        CommissionEntry.objects.create(provider=self.mech, amount=Decimal("30"), kind="cash_commission")
        self.finished("200")
        payment, _ = start_job_payment(self.job, self.owner)
        mark_payment_success(payment.reference, {"ok": True})
        mark_payment_success(payment.reference, {"again": True})  # idempotent
        self.job.refresh_from_db()
        self.assertEqual(self.job.payment_state, "paid")
        self.assertEqual(self.job.payment_method, "in_app")
        self.assertEqual(owed_balance(self.mech), Decimal("0"))
        self.assertEqual(Payment.objects.get(pk=payment.pk).status, PaymentStatus.SUCCESS)

    def test_no_payout_account_means_cash_only(self):
        self.profile.paystack_subaccount_code = ""
        self.profile.save()
        self.finished()
        with self.assertRaises(PaymentError):
            start_job_payment(self.job, self.owner)

    @patch("service_requests.paystack.initialize_transaction")
    def test_provider_settles_what_they_owe(self, init):
        init.return_value = {"authorization_url": "u"}
        CommissionEntry.objects.create(provider=self.mech, amount=Decimal("45"), kind="cash_commission")
        payment, _ = start_balance_payment(self.mech)
        self.assertEqual(payment.amount, Decimal("45.00"))
        self.assertNotIn("subaccount", init.call_args.kwargs or {})
        mark_payment_success(payment.reference)
        self.assertEqual(owed_balance(self.mech), Decimal("0"))

    @patch("service_requests.paystack.initialize_transaction")
    def test_owner_pay_endpoint(self, init):
        init.return_value = {"authorization_url": "https://paystack.test/pay"}
        self.finished("100")
        self.client.force_authenticate(self.owner)
        response = self.client.post(f"/api/v1/requests/requests/{self.request_obj.id}/pay/")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["authorization_url"], "https://paystack.test/pay")


class EarningsAndBalanceTests(PaymentBase):
    def test_earnings_report_commission_and_net(self):
        self.finished("200")
        record_cash_payment(self.job, self.owner)
        self.client.force_authenticate(self.mech)
        data = self.client.get("/api/v1/requests/jobs/earnings/").data
        self.assertEqual(data["all_time"], "200.00")
        self.assertEqual(data["commission_all_time"], "20.00")
        self.assertEqual(data["net_all_time"], "180.00")
        self.assertEqual(data["owed_balance"], "20.00")

    def test_balance_endpoint(self):
        CommissionEntry.objects.create(provider=self.mech, amount=Decimal("12"), kind="cash_commission")
        self.client.force_authenticate(self.mech)
        data = self.client.get("/api/v1/requests/jobs/balance/").data
        self.assertEqual(data["owed"], "12.00")
        self.assertFalse(data["blocked"])


class PayoutDetailsTests(PaymentBase):
    def test_details_must_be_complete_and_valid(self):
        self.client.force_authenticate(self.mech)
        partial = self.client.patch("/api/v1/mechanics/profile/", {"payout_network": "mtn"}, format="json")
        self.assertEqual(partial.status_code, 400)
        bad = self.client.patch(
            "/api/v1/mechanics/profile/",
            {"payout_network": "mtn", "payout_number": "123", "payout_account_name": "Kofi"},
            format="json",
        )
        self.assertEqual(bad.status_code, 400)

    @override_settings(PAYSTACK_SECRET_KEY="sk_test_x")
    @patch("service_requests.paystack.create_subaccount", return_value="ACCT_999")
    def test_saving_details_creates_a_subaccount(self, create):
        self.client.force_authenticate(self.mech)
        response = self.client.patch(
            "/api/v1/mechanics/profile/",
            {"payout_network": "mtn", "payout_number": "0241234567", "payout_account_name": "Kofi Mensah"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["payout_ready"])
        self.assertEqual(create.call_args.kwargs["settlement_bank"], "MTN")

    @override_settings(PAYSTACK_SECRET_KEY="")
    def test_without_a_paystack_key_the_provider_is_just_not_payout_ready(self):
        self.client.force_authenticate(self.mech)
        response = self.client.patch(
            "/api/v1/mechanics/profile/",
            {"payout_network": "mtn", "payout_number": "0241234567", "payout_account_name": "Kofi Mensah"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["payout_ready"])

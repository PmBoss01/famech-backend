import hashlib
import hmac

import requests
from django.conf import settings

PAYSTACK_BASE_URL = "https://api.paystack.co"


def _headers():
    return {"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"}


def is_configured():
    return bool(settings.PAYSTACK_SECRET_KEY)


def initialize_transaction(
    *, email, amount_pesewas, reference, callback_url, subaccount=None, transaction_charge_pesewas=None, metadata=None
):
    """Start a hosted checkout. With a subaccount, Paystack splits the payment:
    `transaction_charge_pesewas` stays with FOMEC and the rest goes to the
    subaccount, which also bears Paystack's own fee (bearer="subaccount")."""
    payload = {
        "email": email,
        "amount": amount_pesewas,
        "currency": "GHS",
        "reference": reference,
        "callback_url": callback_url,
    }
    if metadata:
        payload["metadata"] = metadata
    if subaccount:
        payload["subaccount"] = subaccount
        payload["transaction_charge"] = transaction_charge_pesewas or 0
        payload["bearer"] = "subaccount"
    response = requests.post(f"{PAYSTACK_BASE_URL}/transaction/initialize", json=payload, headers=_headers(), timeout=20)
    response.raise_for_status()
    return response.json()["data"]


def create_subaccount(*, business_name, settlement_bank, account_number):
    """A payout destination for one provider. The commission is set per
    transaction (transaction_charge), so the default split here is 0%."""
    response = requests.post(
        f"{PAYSTACK_BASE_URL}/subaccount",
        json={
            "business_name": business_name,
            "settlement_bank": settlement_bank,
            "account_number": account_number,
            "percentage_charge": 0,
        },
        headers=_headers(),
        timeout=20,
    )
    response.raise_for_status()
    return response.json()["data"]["subaccount_code"]


def verify_transaction(reference):
    response = requests.get(
        f"{PAYSTACK_BASE_URL}/transaction/verify/{reference}",
        headers={"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"},
        timeout=15,
    )
    response.raise_for_status()
    return response.json()


def verify_webhook_signature(payload_body: bytes, signature_header: str) -> bool:
    if not signature_header:
        return False
    expected = hmac.new(
        settings.PAYSTACK_SECRET_KEY.encode("utf-8"), payload_body, hashlib.sha512
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)

from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from service_requests import paystack
from service_requests.services import mark_payment_success


class PaystackWebhookView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        signature = request.headers.get("X-Paystack-Signature", "")
        if not paystack.verify_webhook_signature(request.body, signature):
            return Response(status=401)

        event = request.data.get("event")
        data = request.data.get("data") or {}

        if event == "charge.success":
            reference = data.get("reference")
            if reference:
                mark_payment_success(reference, paystack_data=data)

        return Response(status=200)

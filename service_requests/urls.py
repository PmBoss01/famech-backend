from django.urls import path
from rest_framework.routers import DefaultRouter

from service_requests.views import JobMessagesView, JobViewSet, PaystackWebhookView, ReceivedRatingsView, RequestViewSet

app_name = "service_requests"

router = DefaultRouter()
router.register("requests", RequestViewSet, basename="request")
router.register("jobs", JobViewSet, basename="job")

urlpatterns = router.urls + [
    path("jobs/<uuid:job_id>/messages/", JobMessagesView.as_view(), name="job-messages"),
    path("ratings/received/", ReceivedRatingsView.as_view(), name="ratings-received"),
    path("paystack/webhook/", PaystackWebhookView.as_view(), name="paystack-webhook"),
]

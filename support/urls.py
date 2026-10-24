from django.urls import path

from support.views import GuestSupportMessageListCreateView, SupportMessageListCreateView

app_name = "support"

urlpatterns = [
    path("messages/", SupportMessageListCreateView.as_view(), name="messages"),
    path("guest-messages/", GuestSupportMessageListCreateView.as_view(), name="guest-messages"),
]

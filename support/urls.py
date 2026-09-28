from django.urls import path

from support.views import SupportMessageListCreateView

app_name = "support"

urlpatterns = [
    path("messages/", SupportMessageListCreateView.as_view(), name="messages"),
]

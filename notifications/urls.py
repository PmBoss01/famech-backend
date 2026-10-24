from django.urls import path

from .views import MarkNotificationsReadView, NotificationListView

app_name = "notifications"

urlpatterns = [
    path("", NotificationListView.as_view(), name="list"),
    path("read/", MarkNotificationsReadView.as_view(), name="mark-read"),
]

from django.urls import path

from mechanics.views import MechanicProfileView, NearbyMechanicsView

app_name = "mechanics"

urlpatterns = [
    path("profile/", MechanicProfileView.as_view(), name="profile"),
    path("nearby/", NearbyMechanicsView.as_view(), name="nearby"),
]

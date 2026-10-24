from django.urls import path

from .views import MyDiscountsView, RedeemView

app_name = "promotions"

urlpatterns = [
    path("", MyDiscountsView.as_view(), name="mine"),
    path("redeem/", RedeemView.as_view(), name="redeem"),
]

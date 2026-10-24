from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from rest_framework_simplejwt.views import TokenRefreshView

from users.views import LoginView, VerifyLoginOtpView

urlpatterns = [
    path('admin/', admin.site.urls),
    # LoginView replaces simplejwt's TokenObtainPairView at this same URL —
    # same response shape for accounts without 2FA, so this is a drop-in swap.
    path('api/v1/auth/token/', LoginView.as_view(), name='token_obtain_pair'),
    path('api/v1/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('api/v1/auth/verify-otp/', VerifyLoginOtpView.as_view(), name='verify_otp'),
    path('api/v1/users/', include('users.urls')),
    path('api/v1/mechanics/', include('mechanics.urls')),
    path('api/v1/requests/', include('service_requests.urls')),
    path('api/v1/support/', include('support.urls')),
    path('api/v1/notifications/', include('notifications.urls')),
    path('api/v1/promotions/', include('promotions.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

from django.db.models import Exists, OuterRef
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification, NotificationRead
from .serializers import NotificationSerializer


class NotificationListView(ListAPIView):
    """The signed-in user's admin notifications, newest first (latest 50)."""

    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer
    pagination_class = None

    def get_queryset(self):
        user = self.request.user
        read = NotificationRead.objects.filter(notification=OuterRef("pk"), user=user)
        return Notification.for_user(user).annotate(is_read=Exists(read))[:50]


class MarkNotificationsReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        already = NotificationRead.objects.filter(user=user).values_list("notification_id", flat=True)
        unread = Notification.for_user(user).exclude(id__in=already)
        NotificationRead.objects.bulk_create(
            [NotificationRead(notification=n, user=user) for n in unread], ignore_conflicts=True
        )
        return Response(status=204)

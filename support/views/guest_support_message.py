from rest_framework.exceptions import ValidationError
from rest_framework.generics import ListCreateAPIView
from rest_framework.permissions import AllowAny

from support.models import MessageSender, SupportMessage
from support.serializers import GuestSupportMessageSerializer


class GuestSupportMessageListCreateView(ListCreateAPIView):
    permission_classes = [AllowAny]
    serializer_class = GuestSupportMessageSerializer

    def _token(self):
        token = (
            self.request.query_params.get("token")
            if self.request.method == "GET"
            else self.request.data.get("conversation_token")
        )
        if not token:
            raise ValidationError({"conversation_token": "This field is required."})
        return token

    def get_queryset(self):
        return SupportMessage.objects.filter(user__isnull=True, conversation_token=self._token())

    def list(self, request, *args, **kwargs):
        self.get_queryset().filter(sender=MessageSender.ADMIN, read_by_user=False).update(read_by_user=True)
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(sender=MessageSender.USER, read_by_user=True)

from rest_framework.generics import ListCreateAPIView
from rest_framework.permissions import IsAuthenticated

from support.models import MessageSender, SupportMessage
from support.serializers import SupportMessageSerializer


class SupportMessageListCreateView(ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SupportMessageSerializer

    def get_queryset(self):
        return SupportMessage.objects.filter(user=self.request.user)

    def list(self, request, *args, **kwargs):
        # Opening the conversation is what marks the admin's replies as read
        # — there's no separate "mark as read" action for this MVP chat.
        self.get_queryset().filter(sender=MessageSender.ADMIN, read_by_user=False).update(read_by_user=True)
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user, sender=MessageSender.USER, read_by_user=True)

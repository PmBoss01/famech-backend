from datetime import timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.test import APITestCase

from notifications.models import Audience, Notification
from users.models import CustomUser, Role


class NotificationTests(APITestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="x", role=Role.OWNER)
        self.mech = CustomUser.objects.create_user(username="mech", password="x", role=Role.MECHANIC)

    def titles(self, user):
        self.client.force_authenticate(user)
        return [n["title"] for n in self.client.get("/api/v1/notifications/").data]

    def test_audiences_are_respected(self):
        Notification.objects.create(title="all", audience=Audience.ALL)
        Notification.objects.create(title="owners", audience=Audience.OWNERS)
        Notification.objects.create(title="providers", audience=Audience.PROVIDERS)
        Notification.objects.create(title="just mech", audience=Audience.USER, user=self.mech)
        self.assertCountEqual(self.titles(self.owner), ["all", "owners"])
        self.assertCountEqual(self.titles(self.mech), ["all", "providers", "just mech"])

    def test_mark_read(self):
        Notification.objects.create(title="hello", audience=Audience.ALL)
        self.client.force_authenticate(self.owner)
        self.assertFalse(self.client.get("/api/v1/notifications/").data[0]["is_read"])
        self.assertEqual(self.client.post("/api/v1/notifications/read/").status_code, 204)
        self.assertTrue(self.client.get("/api/v1/notifications/").data[0]["is_read"])
        # Reading is per user.
        self.assertFalse(self.client.force_authenticate(self.mech) or self.client.get("/api/v1/notifications/").data[0]["is_read"])

    def test_nobody_sees_broadcasts_from_before_they_joined(self):
        old = Notification.objects.create(title="old", audience=Audience.ALL)
        Notification.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=30))
        self.assertEqual(self.titles(self.owner), [])

    def test_user_audience_requires_a_user(self):
        with self.assertRaises(ValidationError):
            Notification(title="x", audience=Audience.USER).clean()
        with self.assertRaises(ValidationError):
            Notification(title="x", audience=Audience.ALL, user=self.owner).clean()

    def test_login_required(self):
        self.assertEqual(self.client.get("/api/v1/notifications/").status_code, 401)

from rest_framework import serializers

from users.models import CustomUser, IdentityVerification, phone_number_validator


class UserSerializer(serializers.ModelSerializer):
    # A plain filter().values_list().first() rather than
    # getattr(obj, "identity_verification", None) — the OneToOneField reverse
    # accessor raises RelatedObjectDoesNotExist (not AttributeError) when no
    # row exists, so a bare getattr with a default silently wouldn't catch it.
    verification_status = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "role",
            "phone_number",
            "avatar",
            "notifications_enabled",
            "location_enabled",
            "two_factor_enabled",
            "rating_avg",
            "rating_count",
            "verification_status",
            "last_login",
            "date_joined",
        ]
        read_only_fields = [
            "id",
            "role",
            "rating_avg",
            "rating_count",
            "verification_status",
            "last_login",
            "date_joined",
        ]

    def get_verification_status(self, obj):
        status = IdentityVerification.objects.filter(user=obj).values_list("status", flat=True).first()
        return status or "unverified"


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    # Declared explicitly (required=True) since the model field is blank=True
    # for backward compatibility with pre-existing accounts — re-attach the
    # model's format validator since overriding the field drops DRF's
    # auto-derived one.
    phone_number = serializers.CharField(required=True, validators=[phone_number_validator])

    class Meta:
        model = CustomUser
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "role",
            "phone_number",
            "password",
        ]
        read_only_fields = ["id"]

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = CustomUser(**validated_data)
        user.set_password(password)
        user.save()
        return user

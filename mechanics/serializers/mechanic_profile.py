from rest_framework import serializers

import re

from mechanics.models import MechanicProfile
from mechanics.models.mechanic_profile import WEEKDAYS


TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class MechanicProfileSerializer(serializers.ModelSerializer):
    is_open_now = serializers.SerializerMethodField()
    payout_ready = serializers.BooleanField(read_only=True)
    commission_percent = serializers.SerializerMethodField()

    def get_commission_percent(self, obj):
        from platformconfig.models import commission_percent

        return f"{commission_percent().normalize():f}"

    def get_is_open_now(self, obj):
        return obj.is_open_now()

    def validate_payout_number(self, value):
        if value and not re.fullmatch(r"\d{10}", value):
            raise serializers.ValidationError("Enter a 10-digit Mobile Money number.")
        return value

    def validate(self, attrs):
        # Network, number and account name only make sense together.
        merged = {k: attrs.get(k, getattr(self.instance, k, "")) for k in ("payout_network", "payout_number", "payout_account_name")}
        filled = [bool(v) for v in merged.values()]
        if any(filled) and not all(filled):
            raise serializers.ValidationError(
                {"payout_number": "Give the network, the number and the name on the account together."}
            )
        return attrs

    def validate_working_hours(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Working hours must be an object.")
        cleaned = {}
        for day in WEEKDAYS:
            entry = value.get(day)
            if entry is None:
                continue
            enabled = bool(entry.get("enabled"))
            start, end = entry.get("start", "08:00"), entry.get("end", "18:00")
            if not (TIME_PATTERN.match(str(start)) and TIME_PATTERN.match(str(end))):
                raise serializers.ValidationError(f"{day}: times must look like 08:00.")
            if enabled and start >= end:
                raise serializers.ValidationError(f"{day}: closing time must be after opening time.")
            cleaned[day] = {"enabled": enabled, "start": start, "end": end}
        return cleaned

    class Meta:
        model = MechanicProfile
        fields = [
            "id",
            "service_category",
            "business_name",
            "bio",
            "specialties",
            "years_experience",
            "latitude",
            "longitude",
            "location_landmark",
            "service_radius_km",
            "is_available",
            "is_verified",
            "id_document",
            "working_hours",
            "use_schedule",
            "is_open_now",
            "payout_network",
            "payout_number",
            "payout_account_name",
            "payout_ready",
            "commission_percent",
        ]
        read_only_fields = ["id", "is_verified", "is_open_now", "payout_ready", "commission_percent"]

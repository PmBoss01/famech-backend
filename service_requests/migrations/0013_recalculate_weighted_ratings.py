from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import migrations


def recalculate(apps, schema_editor):
    """Ratings recorded before the weighted formula were stored as plain averages
    (one 5-star review = 5.00). Recompute every rated user with the weighted
    formula: FOMEC's verification star counts as RATING_PRIOR_WEIGHT reviews,
    and an owner's repeat ratings only count RATING_MAX_PER_OWNER times."""
    Rating = apps.get_model("service_requests", "Rating")
    User = apps.get_model("users", "CustomUser")
    weight = Decimal(settings.RATING_PRIOR_WEIGHT)
    prior = Decimal(settings.RATING_PRIOR_VALUE)
    cap = settings.RATING_MAX_PER_OWNER

    for user in User.objects.filter(ratings_received__isnull=False).distinct():
        per_owner, scores = {}, []
        for rater_id, score in Rating.objects.filter(ratee=user).order_by("created_at").values_list("rater_id", "score"):
            per_owner[rater_id] = per_owner.get(rater_id, 0) + 1
            if per_owner[rater_id] <= cap:
                scores.append(score)
        if not scores:
            continue
        total = weight * prior + sum(Decimal(s) for s in scores)
        user.rating_avg = (total / (weight + len(scores))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        user.rating_count = len(scores)
        user.save(update_fields=["rating_avg", "rating_count"])


class Migration(migrations.Migration):
    dependencies = [
        ("service_requests", "0012_platform_settings"),
        ("users", "0010_verification_optional_documents"),
    ]
    operations = [migrations.RunPython(recalculate, migrations.RunPython.noop)]

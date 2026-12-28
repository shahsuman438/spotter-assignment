import uuid

from django.db import models


class Trip(models.Model):
    """A planned trip: the inputs plus the computed plan (routes, checkpoints, ranking).

    Stored so the heatmap endpoint and shared links can reuse a plan without
    recomputing it.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    origin = models.JSONField()
    destination = models.JSONField()
    departure_time = models.DateTimeField()
    load_weight_lb = models.PositiveIntegerField()
    sample_interval_mi = models.PositiveSmallIntegerField()
    result = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        route = f"{self.origin.get('label')} → {self.destination.get('label')}"
        return f"{route} ({self.departure_time:%Y-%m-%d %H:%M})"

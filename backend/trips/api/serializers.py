from __future__ import annotations

from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from trips.domain import LatLon
from trips.services.sampling import haversine_mi
from trips.services.weather import forecast_horizon_end

MAX_LOAD_LB = 80_000  # US federal gross vehicle weight limit
PAST_GRACE = timedelta(minutes=5)
MIN_TRIP_MI = 1.0


class PlaceSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=200)
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)


class PlanRequestSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure_time = serializers.DateTimeField()
    load_weight_lb = serializers.IntegerField(min_value=1, max_value=MAX_LOAD_LB)
    sample_interval_mi = serializers.ChoiceField(choices=[10, 25, 50], default=25)

    def validate_departure_time(self, value):
        now = timezone.now()
        if value < now - PAST_GRACE:
            raise serializers.ValidationError("Departure time is in the past.")
        horizon = forecast_horizon_end(now)
        if value >= horizon:
            raise serializers.ValidationError(
                f"Forecasts are only available until {horizon:%b %d} UTC. "
                "Choose an earlier departure."
            )
        return value

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        if haversine_mi(LatLon(o["lat"], o["lon"]), LatLon(d["lat"], d["lon"])) < MIN_TRIP_MI:
            raise serializers.ValidationError(
                {"destination": "Destination must be at least 1 mile from the origin."}
            )
        return attrs


class GeocodeQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=200, trim_whitespace=True)

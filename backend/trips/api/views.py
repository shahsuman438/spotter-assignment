import logging
from dataclasses import asdict

from django.core.cache import cache
from django.db import connection
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from trips import providers
from trips.api.serializers import GeocodeQuerySerializer, PlanRequestSerializer
from trips.domain import LatLon
from trips.errors import TripNotFound
from trips.models import Trip
from trips.services.geocoding import Place
from trips.services.heatmap import build_heatmap
from trips.services.planner import TripRequest, plan_trip

logger = logging.getLogger(__name__)

HEATMAP_CACHE_TTL_S = 3600


def _check_database() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except Exception:
        logger.exception("Health check: database unreachable")
        return False


def _check_cache() -> bool:
    try:
        cache.set("health:ping", "pong", timeout=5)
        return cache.get("health:ping") == "pong"
    except Exception:
        logger.exception("Health check: cache unreachable")
        return False


class HealthView(APIView):
    """Liveness/readiness probe: reports database and cache connectivity."""

    def get(self, request: Request) -> Response:
        db_ok = _check_database()
        cache_ok = _check_cache()
        healthy = db_ok and cache_ok
        return Response(
            {
                "status": "ok" if healthy else "degraded",
                "db": "ok" if db_ok else "error",
                "cache": "ok" if cache_ok else "error",
            },
            status=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class GeocodeView(APIView):
    """``GET /api/geocode/?q=denver`` → ``[{label, lat, lon}]`` (US places)."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "geocode"

    def get(self, request: Request) -> Response:
        query = GeocodeQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        places = providers.get_geocoder().autocomplete(query.validated_data["q"])
        return Response([asdict(p) for p in places])


class PlanTripView(APIView):
    """``POST /api/trips/plan/``: plan, rank and store a trip (spec section 10)."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "plan"

    def post(self, request: Request) -> Response:
        serializer = PlanRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        req = TripRequest(
            origin=Place(**data["origin"]),
            destination=Place(**data["destination"]),
            departure=data["departure_time"],
            load_lb=data["load_weight_lb"],
            interval_mi=data["sample_interval_mi"],
        )
        result = plan_trip(req, router=providers.get_router(), weather=providers.get_weather())
        trip = Trip.objects.create(
            origin=data["origin"],
            destination=data["destination"],
            departure_time=req.departure,
            load_weight_lb=req.load_lb,
            sample_interval_mi=req.interval_mi,
            result=result,
        )
        return Response({"trip_id": str(trip.id), **result}, status=status.HTTP_201_CREATED)


def _get_trip(trip_id) -> Trip:
    try:
        return Trip.objects.get(pk=trip_id)
    except Trip.DoesNotExist as exc:
        raise TripNotFound("Trip not found.") from exc


class TripDetailView(APIView):
    """``GET /api/trips/<id>/``: a stored plan."""

    def get(self, request: Request, trip_id) -> Response:
        trip = _get_trip(trip_id)
        return Response({"trip_id": str(trip.id), **trip.result})


class TripHeatmapView(APIView):
    """``GET /api/trips/<id>/heatmap/``: corridor heatmap, 0–48 h frames, all metrics."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "heatmap"

    def get(self, request: Request, trip_id) -> Response:
        trip = _get_trip(trip_id)
        key = f"heatmap:v1:{trip.id}"
        payload = cache.get(key)
        if payload is None:
            routes = [
                [LatLon(lat, lon) for lon, lat in route["geometry"]]
                for route in trip.result["routes"]
            ]
            payload = build_heatmap(
                routes, trip.departure_time, trip.load_weight_lb, providers.get_weather()
            )
            if not payload["partial"]:
                cache.set(key, payload, HEATMAP_CACHE_TTL_S)
        return Response(payload)

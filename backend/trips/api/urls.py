from django.urls import path

from trips.api.views import (
    GeocodeView,
    HealthView,
    PlanTripView,
    TripDetailView,
    TripHeatmapView,
)

app_name = "trips"

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("geocode/", GeocodeView.as_view(), name="geocode"),
    path("trips/plan/", PlanTripView.as_view(), name="plan"),
    path("trips/<uuid:trip_id>/", TripDetailView.as_view(), name="trip-detail"),
    path("trips/<uuid:trip_id>/heatmap/", TripHeatmapView.as_view(), name="trip-heatmap"),
]

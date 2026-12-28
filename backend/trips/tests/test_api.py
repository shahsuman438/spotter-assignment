from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from trips import providers
from trips.domain import LatLon, WeatherSample
from trips.errors import NoRoute
from trips.models import Trip
from trips.services.geocoding import Place
from trips.tests.fakes import FakeRouter, FakeWeather, polyline_route

CHI = {"label": "Chicago, IL", "lat": 41.8781, "lon": -87.6298}
DEN = {"label": "Denver, CO", "lat": 39.7392, "lon": -104.9903}


def storm_on_route_a(point: LatLon, at) -> WeatherSample:
    """Severe wind on the northern route (lat > 41.5 west of Iowa), calm elsewhere."""
    wind = 50.0 if point.lat > 41.5 and point.lon < -96 else 8.0
    return WeatherSample(time=at, wind_mph=wind, gust_mph=wind, rain_in_hr=0, snow_in_hr=0)


@pytest.fixture
def client() -> APIClient:
    return APIClient()


@pytest.fixture
def fake_providers(monkeypatch):
    chi, den = LatLon(CHI["lat"], CHI["lon"]), LatLon(DEN["lat"], DEN["lon"])
    # A: faster, but crosses the storm in the north. B: slower, stays south of it.
    north = polyline_route([chi, LatLon(43.0, -96.5), den], mph=60, label="Via I-90")
    south = polyline_route([chi, LatLon(38.8, -96.5), den], mph=50, label="Via I-70")
    router = FakeRouter([north, south])
    weather = FakeWeather(conditions=storm_on_route_a)
    monkeypatch.setattr(providers, "get_router", lambda: router)
    monkeypatch.setattr(providers, "get_weather", lambda: weather)
    return router, weather


def plan_body(**overrides):
    body = {
        "origin": CHI,
        "destination": DEN,
        "departure_time": (timezone.now() + timedelta(hours=2)).isoformat(),
        "load_weight_lb": 42_000,
        "sample_interval_mi": 25,
    }
    body.update(overrides)
    return body


@pytest.mark.django_db
def test_plan_recommends_route_avoiding_severe_weather(client, fake_providers):
    response = client.post(reverse("trips:plan"), plan_body(), format="json")

    assert response.status_code == 201, response.json()
    data = response.json()
    by_id = {r["id"]: r for r in data["routes"]}
    assert by_id["A"]["label"] == "Via I-90"
    assert by_id["A"]["summary"]["level_miles"]["no_travel"] > 0  # 50 mph + 42k lb
    assert data["recommended_route_id"] == "B"
    assert "fewest No Travel miles" in data["recommendation_reason"]
    assert by_id["B"]["summary"]["rank"] == 1
    assert "Only 2 distinct route(s)" in data["warnings"][0]

    checkpoint = by_id["A"]["checkpoints"][0]
    assert set(checkpoint) >= {"mile", "eta", "weather", "levels", "level", "reason", "lat", "lon"}
    assert len(by_id["A"]["geometry"]) == len(by_id["A"]["vertex_offsets_s"])
    assert Trip.objects.filter(pk=data["trip_id"]).exists()


@pytest.mark.django_db
def test_plan_warns_when_weather_grid_was_coarsened(client, fake_providers):
    _, weather = fake_providers
    weather.cell_deg = 0.3

    data = client.post(reverse("trips:plan"), plan_body(), format="json").json()

    assert any("0.3° grid" in w for w in data["warnings"])


@pytest.mark.django_db
def test_plan_checkpoints_follow_interval_and_etas_increase(client, fake_providers):
    data = client.post(
        reverse("trips:plan"), plan_body(sample_interval_mi=50), format="json"
    ).json()
    for route in data["routes"]:
        miles = [c["mile"] for c in route["checkpoints"]]
        etas = [c["eta"] for c in route["checkpoints"]]
        assert miles[0] == 0
        assert miles[1] == 50
        assert miles[-1] == route["distance_mi"]
        assert etas == sorted(etas)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"load_weight_lb": 80_001}, "load_weight_lb"),
        ({"load_weight_lb": 0}, "load_weight_lb"),
        ({"sample_interval_mi": 15}, "sample_interval_mi"),
        ({"departure_time": "2020-01-01T00:00:00Z"}, "departure_time"),
        ({"destination": CHI}, "destination"),
        ({"origin": {"label": "x", "lat": 91, "lon": 0}}, "origin.lat"),
    ],
)
def test_plan_validation_errors(client, fake_providers, overrides, field):
    response = client.post(reverse("trips:plan"), plan_body(**overrides), format="json")
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["field"] == field


@pytest.mark.django_db
def test_plan_departure_beyond_forecast_horizon(client, fake_providers):
    late = (timezone.now() + timedelta(days=17)).isoformat()
    response = client.post(reverse("trips:plan"), plan_body(departure_time=late), format="json")
    assert response.status_code == 400
    assert response.json()["error"]["field"] == "departure_time"


@pytest.mark.django_db
def test_plan_trip_ending_after_horizon(client, fake_providers):
    # Departure is valid, but the ~17-20 h drive ends after the 16-day forecast.
    start_of_last_day = (timezone.now() + timedelta(days=15)).replace(hour=20, minute=0)
    response = client.post(
        reverse("trips:plan"),
        plan_body(departure_time=start_of_last_day.isoformat()),
        format="json",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "outside_forecast_horizon"


@pytest.mark.django_db
def test_plan_no_route_error_shape(client, monkeypatch):
    class NoRouteRouter:
        def routes(self, *args, **kwargs):
            raise NoRoute("No truck route was found between these places.")

    monkeypatch.setattr(providers, "get_router", NoRouteRouter)
    monkeypatch.setattr(providers, "get_weather", FakeWeather)
    response = client.post(reverse("trips:plan"), plan_body(), format="json")
    assert response.status_code == 422
    assert response.json() == {
        "error": {"code": "no_route", "message": "No truck route was found between these places."}
    }


@pytest.mark.django_db
def test_trip_detail_and_heatmap(client, fake_providers):
    trip_id = client.post(reverse("trips:plan"), plan_body(), format="json").json()["trip_id"]

    detail = client.get(reverse("trips:trip-detail", args=[trip_id]))
    assert detail.status_code == 200
    assert detail.json()["trip_id"] == trip_id

    _, weather = fake_providers
    heatmap = client.get(reverse("trips:trip-heatmap", args=[trip_id]))
    assert heatmap.status_code == 200
    body = heatmap.json()
    assert body["hours"] == 48
    assert set(body["metrics"]) == {"risk", "wind", "rain", "snow"}
    requests_before = len(weather.requests)
    client.get(reverse("trips:trip-heatmap", args=[trip_id]))
    assert len(weather.requests) == requests_before  # cached


@pytest.mark.django_db
def test_unknown_trip_is_404(client):
    response = client.get(
        reverse("trips:trip-detail", args=["00000000-0000-0000-0000-000000000000"])
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_geocode(client, monkeypatch):
    class FakeGeocoder:
        def autocomplete(self, text):
            assert text == "denver"
            return [Place("Denver, CO, USA", 39.74, -104.99)]

    monkeypatch.setattr(providers, "get_geocoder", FakeGeocoder)
    response = client.get(reverse("trips:geocode"), {"q": "denver"})
    assert response.status_code == 200
    assert response.json() == [{"label": "Denver, CO, USA", "lat": 39.74, "lon": -104.99}]


def test_geocode_requires_query(client):
    response = client.get(reverse("trips:geocode"), {"q": "d"})
    assert response.status_code == 400
    assert response.json()["error"]["field"] == "q"

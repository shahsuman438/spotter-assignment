from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from trips.domain import LatLon
from trips.errors import UpstreamUnavailable
from trips.services import weather as weather_mod
from trips.services.weather import (
    OpenMeteoWeather,
    WeatherGrid,
    choose_cell,
    forecast_horizon_end,
    grid_key,
    nearest_hour,
)

BASE = "https://meteo.test/v1"
URL = f"{BASE}/forecast"
DAY = datetime(2026, 12, 17, tzinfo=UTC)


def location(days: int = 1, wind=10.0, rain=0.0, snow=0.0, gust=15.0) -> dict:
    hours = 24 * days
    return {
        "hourly": {
            "time": [(DAY + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(hours)],
            "wind_speed_10m": [wind + h for h in range(hours)],  # varies by hour to check indexing
            "wind_gusts_10m": [gust] * hours,
            "rain": [rain] * hours,
            "snowfall": [snow] * hours,
        }
    }


@pytest.fixture
def provider():
    return OpenMeteoWeather(base_url=BASE, client=httpx.Client())


def test_grid_key_snaps_to_tenth_degree():
    assert grid_key(LatLon(41.8781, -87.6298)) == pytest.approx((41.9, -87.6))


@pytest.mark.parametrize(("minute", "expected_hour"), [(0, 8), (29, 8), (30, 9), (59, 9)])
def test_nearest_hour(minute, expected_hour):
    t = DAY.replace(hour=8, minute=minute)
    assert nearest_hour(t).hour == expected_hour


def test_forecast_horizon_end_is_16_days():
    assert forecast_horizon_end(DAY.replace(hour=15)) == DAY + timedelta(days=16)


@respx.mock
def test_grid_fetches_once_per_cell_and_samples_nearest_hour(provider):
    route = respx.get(URL).mock(
        return_value=httpx.Response(200, json=[location(), location(wind=40)])
    )
    a, b = LatLon(41.88, -87.63), LatLon(39.74, -104.99)
    nearby_a = LatLon(41.91, -87.61)  # same 0.1° cell as a

    grid = provider.grid([a, b, nearby_a], start=DAY, end=DAY + timedelta(hours=10))

    assert route.call_count == 1
    params = route.calls[0].request.url.params
    assert params["latitude"] == "39.7,41.9"
    assert params["wind_speed_unit"] == "mph"
    assert params["precipitation_unit"] == "inch"
    assert params["start_date"] == params["end_date"] == "2026-12-17"
    sample = grid.sample(a, DAY.replace(hour=5, minute=40))  # rounds to 06:00
    assert sample is not None
    assert sample.time == DAY.replace(hour=6)
    # Cells are sorted: (39.7, -105.0) first gets location(), (41.9, -87.6) gets wind=40.
    assert sample.wind_mph == 46.0
    assert grid.sample(nearby_a, DAY.replace(hour=6)) == sample


@respx.mock
def test_single_location_response_and_cache_reuse(provider):
    route = respx.get(URL).mock(return_value=httpx.Response(200, json=location(rain=0.3, snow=0.6)))
    p = LatLon(41.88, -87.63)

    first = provider.grid([p], start=DAY, end=DAY + timedelta(hours=3))
    second = provider.grid([p], start=DAY, end=DAY + timedelta(hours=3))

    assert route.call_count == 1  # second call served from cache
    s = second.sample(p, DAY.replace(hour=2))
    assert (s.rain_in_hr, s.snow_in_hr, s.gust_mph) == (0.3, 0.6, 15.0)
    assert first.sample(p, DAY.replace(hour=2)) == s


def test_sample_outside_series_or_null_is_none():
    series = {
        "wind_speed_10m": [10.0, None],
        "wind_gusts_10m": [None, None],
        "rain": [None, 0.1],
        "snowfall": [0.0, 0.0],
    }
    grid = WeatherGrid(start=DAY, series={(41.9, -87.6): series})
    p = LatLon(41.9, -87.6)
    s = grid.sample(p, DAY)
    assert s.gust_mph == 10.0  # missing gust falls back to wind
    assert s.rain_in_hr == 0.0  # missing precipitation counts as none
    assert grid.sample(p, DAY + timedelta(hours=1)) is None  # missing wind
    assert grid.sample(p, DAY + timedelta(hours=5)) is None  # beyond series
    assert grid.sample(LatLon(10, 10), DAY) is None  # unknown cell


@respx.mock
def test_partial_failure_marks_grid_failed(provider, monkeypatch):
    monkeypatch.setattr(weather_mod, "CHUNK_SIZE", 1)
    monkeypatch.setattr("trips.services.http.time.sleep", lambda s: None)
    respx.get(URL, params={"latitude": "10.0"}).mock(
        return_value=httpx.Response(200, json=location())
    )
    respx.get(URL, params={"latitude": "20.0"}).mock(return_value=httpx.Response(500))

    grid = provider.grid([LatLon(10, 10), LatLon(20, 20)], start=DAY, end=DAY)

    assert grid.failed
    assert grid.sample(LatLon(10, 10), DAY) is not None
    assert grid.sample(LatLon(20, 20), DAY) is None


@respx.mock
def test_total_failure_raises(provider, monkeypatch):
    monkeypatch.setattr("trips.services.http.time.sleep", lambda s: None)
    respx.get(URL).mock(return_value=httpx.Response(500))
    with pytest.raises(UpstreamUnavailable):
        provider.grid([LatLon(10, 10)], start=DAY, end=DAY)


@respx.mock
def test_requests_extra_day_when_end_rounds_past_midnight(provider):
    route = respx.get(URL).mock(return_value=httpx.Response(200, json=location(days=2)))
    provider.grid([LatLon(10, 10)], start=DAY, end=DAY.replace(hour=23, minute=45))
    assert route.calls[0].request.url.params["end_date"] == "2026-12-18"


def test_choose_cell_keeps_fine_grid_within_budget():
    points = [LatLon(40.0, -100 + i * 0.1) for i in range(50)]
    assert choose_cell(points, max_locations=50) == pytest.approx(0.1)


def test_choose_cell_coarsens_until_cells_fit_budget():
    points = [LatLon(40.0, -100 + i * 0.1) for i in range(100)]  # 100 distinct 0.1° cells
    cell = choose_cell(points, max_locations=40)
    assert cell == pytest.approx(0.3)
    assert len({grid_key(p, cell) for p in points}) <= 40


def test_grid_key_on_coarse_cell_stays_on_tenth_degree_lattice():
    assert grid_key(LatLon(41.8781, -87.6298), 0.3) == pytest.approx((42.0, -87.6))


@respx.mock
def test_many_points_are_fetched_on_a_coarser_grid(provider, monkeypatch):
    monkeypatch.setattr(weather_mod, "MAX_LOCATIONS", 2)
    seen = []

    def reply(request):
        lats = request.url.params["latitude"].split(",")
        seen.append(len(lats))
        return httpx.Response(200, json=[location() for _ in lats])

    respx.get(URL).mock(side_effect=reply)
    points = [LatLon(40.0, -100.0), LatLon(40.0, -99.9), LatLon(40.0, -99.8), LatLon(40.0, -99.7)]

    grid = provider.grid(points, start=DAY, end=DAY)

    assert grid.cell_deg > 0.1
    assert len(seen) == 1 and seen[0] <= 2
    assert all(grid.sample(p, DAY) is not None for p in points)

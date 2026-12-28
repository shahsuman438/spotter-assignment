import base64
from datetime import UTC, datetime

import pytest

from trips.domain import LatLon, WeatherSample
from trips.services.geometry import simplify_indices
from trips.services.heatmap import HOURS, MISSING, build_heatmap, corridor_points
from trips.services.sampling import haversine_mi
from trips.tests.fakes import FakeWeather, straight_route

DEPART = datetime(2026, 12, 17, 8, 40, tzinfo=UTC)
CHI, DEN = LatLon(41.8781, -87.6298), LatLon(39.7392, -104.9903)


def test_simplify_keeps_endpoints_and_corners():
    pts = [LatLon(0, x / 10) for x in range(11)] + [LatLon(y / 10, 1.0) for y in range(1, 11)]
    keep = simplify_indices(pts, tolerance_deg=0.001)
    assert keep == [0, 10, 20]  # start, the corner, end


def test_simplify_short_inputs():
    assert simplify_indices([LatLon(0, 0)], 0.1) == [0]
    assert simplify_indices([LatLon(0, 0), LatLon(1, 1)], 0.1) == [0, 1]


def test_corridor_points_within_buffer_and_capped():
    route = straight_route(CHI, DEN).geometry
    points, spacing = corridor_points([route], buffer_mi=30, max_points=400)
    assert 50 < len(points) <= 400
    assert spacing >= 0.1
    # Every point is within the buffer of the route (checked against dense samples).
    for p in points[::10]:
        assert min(haversine_mi(p, q) for q in route) <= 31


def test_corridor_points_empty():
    assert corridor_points([]) == ([], 0.0)


def windy_west(point: LatLon, at: datetime) -> WeatherSample | None:
    if point.lon < -103:
        return None  # no data in the far west
    wind = 40.0 if point.lon < -95 else 10.0
    return WeatherSample(time=at, wind_mph=wind, gust_mph=wind, rain_in_hr=0.123, snow_in_hr=0.5)


def test_build_heatmap_frames_and_encoding():
    route = straight_route(CHI, DEN).geometry
    weather = FakeWeather(conditions=windy_west)

    hm = build_heatmap([route], DEPART, load_lb=45_000, weather=weather)

    n = len(hm["points"])
    assert hm["hours"] == HOURS
    assert hm["start_hour"] == "2026-12-17T08:00:00+00:00"
    _, start, end = weather.requests[0]
    assert (end - start).total_seconds() == HOURS * 3600

    def decode(metric):
        raw = base64.b64decode(hm["metrics"][metric]["data"])
        assert len(raw) == (HOURS + 1) * n
        return raw

    risk, wind, rain, snow = (decode(m) for m in ("risk", "wind", "rain", "snow"))
    for k, (lon, _lat) in enumerate(hm["points"]):
        if lon < -103:
            assert risk[k] == wind[k] == MISSING
        elif lon < -95:
            assert risk[k] == 3  # 40 mph + 45,000 lb -> Severe by load rule
            assert wind[k] == 40
        else:
            assert risk[k] == 1  # snow 0.5 in/hr -> Moderate
        if lon >= -103:
            assert rain[k] == 12  # 0.123 in/hr * 100, rounded
            assert snow[k] == 25  # 0.5 in/hr * 50
    assert hm["metrics"]["rain"]["per_unit"] == 100
    assert hm["partial"] is False


def test_build_heatmap_reports_partial():
    route = straight_route(CHI, DEN).geometry
    hm = build_heatmap([route], DEPART, 10_000, FakeWeather(failed=True))
    assert hm["partial"] is True


@pytest.mark.parametrize("buffer_mi", [10, 30])
def test_corridor_spacing_grows_to_respect_cap(buffer_mi):
    route = straight_route(LatLon(40.7, -74.0), LatLon(34.0, -118.2)).geometry  # NY -> LA
    points, _ = corridor_points([route], buffer_mi=buffer_mi, max_points=300)
    assert 0 < len(points) <= 300

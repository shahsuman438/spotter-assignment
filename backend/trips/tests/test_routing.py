import json

import httpx
import pytest
import respx

from trips.domain import LatLon, RouteStep
from trips.errors import NoRoute, NotConfigured, UpstreamUnavailable
from trips.services.routing import (
    OrsRouter,
    dedupe,
    is_duplicate,
    parse_feature,
    route_label,
    via_points,
)
from trips.services.sampling import haversine_mi
from trips.tests.fakes import straight_route

BASE = "https://ors.test"
URL = f"{BASE}/openrouteservice/v2/directions/driving-hgv/geojson"
CHI, DEN = LatLon(41.8781, -87.6298), LatLon(39.7392, -104.9903)
MIL, WAUK = LatLon(43.0389, -87.9065), LatLon(43.0117, -88.2315)  # ~17 mi apart


def feature(coords, duration=3600.0, distance=60.0, name="I 80"):
    """Minimal ORS GeoJSON feature; coords are [lon, lat]."""
    n = len(coords)
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": coords},
        "properties": {
            "summary": {"distance": distance, "duration": duration},
            "segments": [
                {
                    "steps": [
                        {
                            "way_points": [0, n - 1],
                            "duration": duration,
                            "distance": distance,
                            "name": name,
                        },
                        {"way_points": [n - 1, n - 1], "duration": 0, "distance": 0, "name": "-"},
                    ]
                }
            ],
        },
    }


def line(a: LatLon, b: LatLon, n: int = 30, bend: float = 0.0):
    """[lon, lat] coordinates from a to b, optionally bowed sideways by ``bend`` degrees."""
    out = []
    for i in range(n):
        t = i / (n - 1)
        bow = bend * 4 * t * (1 - t)
        out.append([a.lon + (b.lon - a.lon) * t, a.lat + (b.lat - a.lat) * t + bow])
    return out


def fc(*features):
    return {"type": "FeatureCollection", "features": list(features)}


@pytest.fixture
def router():
    return OrsRouter(api_key="test-key", base_url=BASE, client=httpx.Client())


def test_parse_feature_normalizes_geometry_and_steps():
    f = feature([[-87.6, 41.8], [-88.0, 41.9], [-88.5, 42.0]], duration=5400, distance=55.5)
    route = parse_feature(f)
    assert route.geometry[0] == LatLon(41.8, -87.6)
    assert route.distance_mi == 55.5
    assert route.duration_s == 5400
    assert route.steps[0] == RouteStep(0, 2, 5400, 55.5, "I 80")
    assert route.label == "Via I-80"


def test_route_label_prefers_numbered_highways_and_ranks_by_distance():
    steps = [
        RouteStep(0, 1, 0, 300, "I 80 Expr, Ronald Reagan Memorial Tollway"),
        RouteStep(1, 2, 0, 100, "Ronald Reagan Memorial Tollway, I 88"),
        RouteStep(2, 3, 0, 150, "US 34"),
        RouteStep(3, 4, 0, 500, "-"),
        RouteStep(4, 5, 0, 5, "Main Street"),
    ]
    assert route_label(steps) == "Via I-80 & US-34"


def test_route_label_empty_when_no_names():
    assert route_label([RouteStep(0, 1, 0, 10, "-")]) == ""


def test_via_points_are_perpendicular_and_symmetric():
    vias = via_points(CHI, DEN)
    assert len(vias) == 4
    straight = haversine_mi(CHI, DEN)
    mid = LatLon((CHI.lat + DEN.lat) / 2, (CHI.lon + DEN.lon) / 2)
    # First pair: ±15% offsets, equidistant from both ends (perpendicular bisector).
    for via, frac in zip(vias[:2], (0.15, 0.15), strict=True):
        assert haversine_mi(mid, via) == pytest.approx(frac * straight, rel=0.03)
        assert haversine_mi(CHI, via) == pytest.approx(haversine_mi(DEN, via), rel=0.03)
    # Opposite sides of the line.
    assert (vias[0].lat - mid.lat) * (vias[1].lat - mid.lat) < 0


def test_duplicate_detection():
    a = straight_route(CHI, DEN)
    same = straight_route(CHI, DEN, n=80)
    far = straight_route(LatLon(30, -95), LatLon(33, -100))
    assert is_duplicate(same, [a])
    assert not is_duplicate(far, [a])
    assert dedupe([a, same, far]) == [a, far]


@respx.mock
def test_long_trip_generates_alternatives_via_points(router):
    direct = feature(line(CHI, DEN), duration=60_000, name="I 80")
    north = feature(line(CHI, DEN, bend=1.5), duration=66_000, name="US 20")
    south = feature(line(CHI, DEN, bend=-1.5), duration=67_000, name="I 70")
    route = respx.post(URL).mock(
        side_effect=[
            httpx.Response(200, json=fc(direct)),
            httpx.Response(200, json=fc(north)),
            httpx.Response(200, json=fc(south)),
        ]
    )

    routes = router.routes(CHI, DEN)

    assert [r.label for r in routes] == ["Via I-80", "Via US-20", "Via I-70"]
    assert [r.is_generated_alternative for r in routes] == [False, True, True]
    first_body = json.loads(route.calls[0].request.content)
    assert "alternative_routes" not in first_body  # over ORS's 100 km limit
    assert first_body["radiuses"] == [-1, -1]
    assert len(json.loads(route.calls[1].request.content)["coordinates"]) == 3
    assert route.calls[0].request.headers["Authorization"] == "test-key"


@respx.mock
def test_short_trip_uses_ors_alternatives(router):
    alts = fc(
        feature(line(MIL, WAUK), duration=1500, name="I 94"),
        feature(line(MIL, WAUK, bend=0.05), duration=1700, name="WI 59"),
        feature(line(MIL, WAUK, bend=-0.05), duration=1800, name="US 18"),
    )
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=alts))

    routes = router.routes(MIL, WAUK)

    assert len(routes) == 3
    assert not any(r.is_generated_alternative for r in routes)
    assert json.loads(route.calls[0].request.content)["alternative_routes"]["target_count"] == 3
    assert route.call_count == 1


@respx.mock
def test_alternatives_limit_error_falls_back_to_single_route(router):
    too_long = {"error": {"code": 2004, "message": "must not be greater than 100000.0 meters"}}
    single = fc(feature(line(MIL, WAUK)))
    respx.post(URL).mock(
        side_effect=[
            httpx.Response(400, json=too_long),
            httpx.Response(200, json=single),
            # via-point attempts: all duplicates of the direct route
            *[httpx.Response(200, json=single)] * 4,
        ]
    )
    routes = router.routes(MIL, WAUK)
    assert len(routes) == 1


@respx.mock
def test_slow_and_duplicate_alternatives_are_dropped(router):
    direct = feature(line(CHI, DEN), duration=60_000)
    too_slow = feature(line(CHI, DEN, bend=2.0), duration=60_000 * 1.7)
    duplicate = feature(line(CHI, DEN), duration=61_000)
    good = feature(line(CHI, DEN, bend=-1.5), duration=65_000, name="I 70")
    respx.post(URL).mock(
        side_effect=[
            httpx.Response(200, json=fc(direct)),
            httpx.Response(200, json=fc(too_slow)),
            httpx.Response(200, json=fc(duplicate)),
            httpx.Response(200, json=fc(good)),
            httpx.Response(404, json={"error": {"code": 2010, "message": "no routable point"}}),
        ]
    )
    routes = router.routes(CHI, DEN)
    assert [r.label for r in routes] == ["Via I-80", "Via I-70"]


@respx.mock
def test_no_route_error(router):
    respx.post(URL).mock(
        return_value=httpx.Response(404, json={"error": {"code": 2010, "message": "x"}})
    )
    with pytest.raises(NoRoute):
        router.routes(CHI, DEN)


@respx.mock
def test_rejected_key(router):
    respx.post(URL).mock(return_value=httpx.Response(403, json={"error": "Access denied"}))
    with pytest.raises(NotConfigured):
        router.routes(CHI, DEN)


@respx.mock
def test_server_errors_retry_then_raise(router, monkeypatch):
    monkeypatch.setattr("trips.services.http.time.sleep", lambda s: None)
    route = respx.post(URL).mock(return_value=httpx.Response(503))
    with pytest.raises(UpstreamUnavailable):
        router.routes(CHI, DEN)
    assert route.call_count == 2


def test_missing_key():
    with pytest.raises(NotConfigured):
        OrsRouter(api_key="", base_url=BASE).routes(CHI, DEN)

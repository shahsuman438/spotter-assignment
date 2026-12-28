from datetime import UTC, datetime, timedelta

import pytest

from trips.domain import LatLon, RouteCandidate, RouteStep
from trips.services.sampling import (
    build_checkpoints,
    checkpoint_miles,
    cumulative_distances,
    haversine_mi,
    interpolate,
    point_at,
    vertex_offsets_s,
)

DEPART = datetime(2026, 12, 17, 8, tzinfo=UTC)


def test_haversine_known_distance():
    # One degree of latitude is ~69.09 miles.
    assert haversine_mi(LatLon(0, 0), LatLon(1, 0)) == pytest.approx(69.09, abs=0.05)


@pytest.mark.parametrize(
    ("total", "interval", "expected"),
    [
        (100, 25, [0, 25, 50, 75, 100]),
        (60, 25, [0, 25, 60]),  # last regular (50) is 10 mi from the end (< 12.5): dropped
        (63, 25, [0, 25, 50, 63]),  # 13 mi from the end (>= 12.5): kept
        (5, 25, [0, 5]),  # shorter than one interval: origin + destination
        (20, 10, [0, 10, 20]),
    ],
)
def test_checkpoint_miles(total, interval, expected):
    assert checkpoint_miles(total, interval) == pytest.approx(expected)


def test_checkpoint_miles_rejects_bad_interval():
    with pytest.raises(ValueError):
        checkpoint_miles(100, 0)


def test_interpolate_and_clamp():
    xs, ys = [0, 10, 20], [0, 100, 300]
    assert interpolate(xs, ys, 5) == 50
    assert interpolate(xs, ys, 15) == 200
    assert interpolate(xs, ys, -1) == 0
    assert interpolate(xs, ys, 99) == 300


def straight_line(n_vertices: int) -> list[LatLon]:
    # Points along the equator, 1/n degree apart.
    return [LatLon(0.0, i / (n_vertices - 1)) for i in range(n_vertices)]


def test_point_at_midpoint():
    pts = straight_line(3)
    cum = cumulative_distances(pts)
    mid = point_at(pts, cum, cum[-1] / 2)
    assert mid.lon == pytest.approx(0.5)
    assert mid.lat == pytest.approx(0.0)


def test_vertex_offsets_follow_step_speeds():
    # 5 vertices evenly spaced. Step 1 covers vertices 0..2 slowly (1 h),
    # step 2 covers 2..4 fast (0.25 h).
    pts = straight_line(5)
    cum = cumulative_distances(pts)
    steps = [
        RouteStep(0, 2, duration_s=3600, distance_mi=cum[2]),
        RouteStep(2, 4, duration_s=900, distance_mi=cum[4] - cum[2]),
    ]
    times = vertex_offsets_s(cum, steps, total_duration_s=4500)
    assert times == pytest.approx([0, 1800, 3600, 4050, 4500])


def test_vertex_offsets_without_steps_uses_average_speed():
    cum = [0.0, 10.0, 30.0]
    assert vertex_offsets_s(cum, [], total_duration_s=3000) == pytest.approx([0, 1000, 3000])


def test_vertex_offsets_handles_zero_length_arrival_step():
    cum = [0.0, 10.0, 20.0]
    steps = [RouteStep(0, 2, 2000, 20), RouteStep(2, 2, 0, 0)]
    assert vertex_offsets_s(cum, steps, 2000) == pytest.approx([0, 1000, 2000])


def test_build_checkpoints_etas_use_step_durations():
    pts = straight_line(5)
    raw = cumulative_distances(pts)
    route = RouteCandidate(
        geometry=tuple(pts),
        distance_mi=raw[-1],
        duration_s=4500,
        steps=(
            RouteStep(0, 2, 3600, raw[2]),
            RouteStep(2, 4, 900, raw[4] - raw[2]),
        ),
    )
    interval = raw[-1] / 4  # one checkpoint per vertex
    checkpoints, offsets = build_checkpoints(route, DEPART, interval)

    assert [c.index for c in checkpoints] == [0, 1, 2, 3, 4]
    assert [c.eta - DEPART for c in checkpoints] == [
        timedelta(seconds=s) for s in (0, 1800, 3600, 4050, 4500)
    ]
    assert checkpoints[0].point == pts[0]
    assert checkpoints[-1].point == pts[-1]
    assert offsets[-1] == pytest.approx(4500)


def test_build_checkpoints_scales_miles_to_provider_distance():
    pts = straight_line(3)
    route = RouteCandidate(geometry=tuple(pts), distance_mi=100.0, duration_s=3600, steps=())
    checkpoints, _ = build_checkpoints(route, DEPART, 25)
    assert [c.mile for c in checkpoints] == pytest.approx([0, 25, 50, 75, 100])
    assert checkpoints[2].eta - DEPART == timedelta(minutes=30)

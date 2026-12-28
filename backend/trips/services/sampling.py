"""Checkpoints along a route and the truck's ETA at each (spec section 7). Pure functions.

ETAs come from the routing provider's per-step durations, spread over each step's
vertices in proportion to distance, so slow city streets and fast highways keep
their real timing. There is no constant-speed assumption.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Sequence
from datetime import datetime, timedelta
from itertools import pairwise

from trips.domain import Checkpoint, LatLon, RouteCandidate, RouteStep

EARTH_RADIUS_MI = 3958.7613


def haversine_mi(a: LatLon, b: LatLon) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def cumulative_distances(points: Sequence[LatLon]) -> list[float]:
    """Distance in miles from the first point to each vertex."""
    out = [0.0]
    for prev, cur in pairwise(points):
        out.append(out[-1] + haversine_mi(prev, cur))
    return out


def vertex_offsets_s(
    cum_mi: Sequence[float], steps: Sequence[RouteStep], total_duration_s: float
) -> list[float]:
    """Seconds from departure at which the truck reaches each vertex.

    Each step's duration is spread over its vertices in proportion to distance.
    Without steps, falls back to a constant average speed over the whole route.
    """
    n = len(cum_mi)
    total_mi = cum_mi[-1]
    if not steps:
        if total_mi == 0:
            return [0.0] * n
        return [total_duration_s * d / total_mi for d in cum_mi]

    times = [0.0] * n
    elapsed = 0.0
    for step in steps:
        s, e = step.start_index, min(step.end_index, n - 1)
        span = cum_mi[e] - cum_mi[s]
        for i in range(s + 1, e + 1):
            frac = (cum_mi[i] - cum_mi[s]) / span if span > 0 else 1.0
            times[i] = elapsed + step.duration_s * frac
        elapsed += step.duration_s
    # Vertices after the last step (should not happen with ORS) keep the final time.
    last = max(step.end_index for step in steps)
    for i in range(min(last, n - 1) + 1, n):
        times[i] = elapsed
    return times


def interpolate(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    """Piecewise-linear y(x) for ascending xs, clamped to the ends."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect_left(xs, x)
    x0, x1 = xs[i - 1], xs[i]
    if x1 == x0:
        return ys[i]
    t = (x - x0) / (x1 - x0)
    return ys[i - 1] + t * (ys[i] - ys[i - 1])


def point_at(points: Sequence[LatLon], cum_mi: Sequence[float], mile: float) -> LatLon:
    """Position at a distance along the polyline (linear between vertices)."""
    if mile <= 0:
        return points[0]
    if mile >= cum_mi[-1]:
        return points[-1]
    i = bisect_left(cum_mi, mile)
    d0, d1 = cum_mi[i - 1], cum_mi[i]
    t = 0.0 if d1 == d0 else (mile - d0) / (d1 - d0)
    a, b = points[i - 1], points[i]
    return LatLon(a.lat + t * (b.lat - a.lat), a.lon + t * (b.lon - a.lon))


def checkpoint_miles(total_mi: float, interval_mi: float) -> list[float]:
    """Mile 0, every ``interval_mi``, and the destination.

    If the last regular checkpoint falls within half an interval of the
    destination, it is dropped: the destination checkpoint already covers it.
    """
    if interval_mi <= 0:
        raise ValueError("interval_mi must be positive")
    marks: list[float] = []
    k = 0
    while k * interval_mi < total_mi:
        marks.append(k * interval_mi)
        k += 1
    if len(marks) > 1 and total_mi - marks[-1] < interval_mi / 2:
        marks.pop()
    marks.append(total_mi)
    return marks


def scaled_cumulative_distances(route: RouteCandidate) -> list[float]:
    """Cumulative vertex distances, scaled so the total matches the provider's distance.

    The provider measures along the road network; haversine between vertices is a
    hair shorter. Scaling keeps checkpoint miles consistent with the displayed distance.
    """
    cum = cumulative_distances(route.geometry)
    if cum[-1] > 0 and route.distance_mi > 0:
        scale = route.distance_mi / cum[-1]
        cum = [d * scale for d in cum]
    return cum


def build_checkpoints(
    route: RouteCandidate, departure: datetime, interval_mi: float
) -> tuple[list[Checkpoint], list[float]]:
    """Checkpoints with positions and ETAs, plus per-vertex time offsets (seconds).

    The vertex offsets are returned so callers can animate the truck along the route.
    """
    cum = scaled_cumulative_distances(route)
    offsets = vertex_offsets_s(cum, route.steps, route.duration_s)
    checkpoints = [
        Checkpoint(
            index=i,
            mile=mile,
            point=point_at(route.geometry, cum, mile),
            eta=departure + timedelta(seconds=interpolate(cum, offsets, mile)),
        )
        for i, mile in enumerate(checkpoint_miles(cum[-1], interval_mi))
    ]
    return checkpoints, offsets

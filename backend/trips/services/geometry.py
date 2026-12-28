"""Geometry helpers: polyline simplification for display. Pure functions."""

from __future__ import annotations

from collections.abc import Sequence

from trips.domain import LatLon


def _perp_dist_sq(p: LatLon, a: LatLon, b: LatLon) -> float:
    """Squared distance (degrees², flat approximation) from p to segment ab."""
    dx, dy = b.lon - a.lon, b.lat - a.lat
    if dx == 0 and dy == 0:
        return (p.lon - a.lon) ** 2 + (p.lat - a.lat) ** 2
    t = max(0.0, min(1.0, ((p.lon - a.lon) * dx + (p.lat - a.lat) * dy) / (dx * dx + dy * dy)))
    px, py = a.lon + t * dx, a.lat + t * dy
    return (p.lon - px) ** 2 + (p.lat - py) ** 2


def simplify_indices(points: Sequence[LatLon], tolerance_deg: float) -> list[int]:
    """Douglas–Peucker: indices of the vertices to keep (always the first and last).

    Iterative (explicit stack) so long routes can't hit the recursion limit.
    """
    n = len(points)
    if n <= 2:
        return list(range(n))
    tol_sq = tolerance_deg * tolerance_deg
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        start, end = stack.pop()
        max_d, max_i = -1.0, -1
        a, b = points[start], points[end]
        for i in range(start + 1, end):
            d = _perp_dist_sq(points[i], a, b)
            if d > max_d:
                max_d, max_i = d, i
        if max_i != -1 and max_d > tol_sq:
            keep[max_i] = True
            stack.append((start, max_i))
            stack.append((max_i, end))
    return [i for i, k in enumerate(keep) if k]

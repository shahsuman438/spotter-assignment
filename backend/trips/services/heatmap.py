"""Corridor weather heatmap with 0–48 h frames (spec section 8).

Grid points cover a buffer around all routes. Spacing is a multiple of the 0.1°
weather grid, so points share forecast cells (and cache entries) with checkpoints.
Spacing grows until the point count fits ``MAX_POINTS``, which keeps the payload
and the Open-Meteo call budget bounded.

Every metric is packed as ``hours x points`` unsigned bytes (row-major), base64
encoded: ~30 KB per metric for 600 points. The client decodes once and switches
frames locally, so the slider never refetches.
"""

from __future__ import annotations

import base64
import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta

from trips.domain import LatLon
from trips.services import risk
from trips.services.sampling import cumulative_distances
from trips.services.weather import WeatherProvider

HOURS = 48  # frames 0..48 inclusive
BUFFER_MI = 30.0
MAX_POINTS = 300  # plus a plan's <=250 weather cells: under Open-Meteo's ~600/min
ROUTE_SAMPLE_MI = 3.0
MILES_PER_DEG_LAT = 69.0
MISSING = 255

# metric -> (bytes per unit, display max in units, unit)
METRICS: dict[str, tuple[float, float, str]] = {
    "risk": (1.0, 4.0, "level"),
    "wind": (1.0, 60.0, "mph"),
    "rain": (100.0, 1.0, "in/hr"),
    "snow": (50.0, 3.0, "in/hr"),
}


def _downsample(route: Sequence[LatLon], step_mi: float) -> list[LatLon]:
    cum = cumulative_distances(route)
    out, next_mark = [], 0.0
    for p, d in zip(route, cum, strict=True):
        if d >= next_mark:
            out.append(p)
            next_mark = d + step_mi
    out.append(route[-1])
    return out


def _flat_dist_mi(a: LatLon, b: LatLon, cos_lat: float) -> float:
    return math.hypot(
        (a.lat - b.lat) * MILES_PER_DEG_LAT, (a.lon - b.lon) * MILES_PER_DEG_LAT * cos_lat
    )


def corridor_points(
    routes: Sequence[Sequence[LatLon]],
    buffer_mi: float = BUFFER_MI,
    max_points: int = MAX_POINTS,
) -> tuple[list[LatLon], float]:
    """Grid points within ``buffer_mi`` of any route, and the spacing used (degrees)."""
    samples = [p for r in routes if r for p in _downsample(r, ROUTE_SAMPLE_MI)]
    if not samples:
        return [], 0.0
    mean_lat = sum(p.lat for p in samples) / len(samples)
    cos_lat = math.cos(math.radians(mean_lat))
    bucket_deg = buffer_mi / MILES_PER_DEG_LAT  # >= buffer in both axes (lon degrees are shorter)

    buckets: dict[tuple[int, int], list[LatLon]] = defaultdict(list)
    for p in samples:
        buckets[(math.floor(p.lat / bucket_deg), math.floor(p.lon / bucket_deg))].append(p)

    # Initial spacing from a rough corridor-area estimate, then grow until it fits.
    longest_mi = max(cumulative_distances(r)[-1] for r in routes if r)
    area_sq_mi = (longest_mi + 2 * buffer_mi) * 2 * buffer_mi * 1.5
    cell_sq_mi = area_sq_mi / max_points
    spacing = max(0.1, math.ceil(math.sqrt(cell_sq_mi / cos_lat) / MILES_PER_DEG_LAT * 10) / 10)

    while True:
        points = _grid_in_buffer(buckets, bucket_deg, spacing, buffer_mi, cos_lat)
        if len(points) <= max_points:
            return points, spacing
        spacing = round(spacing + 0.1, 1)


def _grid_in_buffer(
    buckets: dict[tuple[int, int], list[LatLon]],
    bucket_deg: float,
    spacing: float,
    buffer_mi: float,
    cos_lat: float,
) -> list[LatLon]:
    # Lon spacing widened by 1/cos(lat) so cells are roughly square on the ground.
    lon_spacing = round(spacing / max(cos_lat, 0.3) / 0.1) * 0.1 or spacing
    candidates: set[tuple[int, int]] = set()
    for bi, bj in buckets:
        lat0, lat1 = (bi - 1) * bucket_deg, (bi + 2) * bucket_deg
        lon0, lon1 = (bj - 1) * bucket_deg, (bj + 2) * bucket_deg
        for i in range(math.ceil(lat0 / spacing), math.floor(lat1 / spacing) + 1):
            for j in range(math.ceil(lon0 / lon_spacing), math.floor(lon1 / lon_spacing) + 1):
                candidates.add((i, j))

    points = []
    for i, j in sorted(candidates):
        p = LatLon(round(i * spacing, 4), round(j * lon_spacing, 4))
        bi, bj = math.floor(p.lat / bucket_deg), math.floor(p.lon / bucket_deg)
        near = (
            q for di in (-1, 0, 1) for dj in (-1, 0, 1) for q in buckets.get((bi + di, bj + dj), ())
        )
        if any(_flat_dist_mi(p, q, cos_lat) <= buffer_mi for q in near):
            points.append(p)
    return points


def build_heatmap(
    routes: Sequence[Sequence[LatLon]],
    departure: datetime,
    load_lb: float,
    weather: WeatherProvider,
) -> dict:
    points, spacing = corridor_points(routes)
    start = departure.replace(minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=HOURS)
    grid = weather.grid(points, start=start, end=end)

    n_frames = HOURS + 1
    packed = {m: bytearray(n_frames * len(points)) for m in METRICS}
    for h in range(n_frames):
        t = start + timedelta(hours=h)
        base = h * len(points)
        for k, p in enumerate(points):
            sample = grid.sample(p, t)
            if sample is None:
                for buf in packed.values():
                    buf[base + k] = MISSING
                continue
            values = {
                "risk": float(risk.assess(sample, load_lb).level),
                "wind": sample.wind_mph,
                "rain": sample.rain_in_hr,
                "snow": sample.snow_in_hr,
            }
            for metric, (per_unit, _, _) in METRICS.items():
                packed[metric][base + k] = min(
                    MISSING - 1, max(0, round(values[metric] * per_unit))
                )

    return {
        "start_hour": start.isoformat(),
        "hours": HOURS,
        "spacing_deg": spacing,
        "points": [[p.lon, p.lat] for p in points],
        "missing_value": MISSING,
        "metrics": {
            metric: {
                "unit": unit,
                "per_unit": per_unit,
                "display_max": display_max,
                "data": base64.b64encode(bytes(packed[metric])).decode("ascii"),
            }
            for metric, (per_unit, display_max, unit) in METRICS.items()
        },
        "partial": grid.failed,
    }

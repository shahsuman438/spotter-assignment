"""Hourly forecasts from Open-Meteo, batched and cached (spec 9.2, 13).

- Points are snapped to a 0.1° grid (~7 mi), so nearby checkpoints, the three
  routes and the heatmap share one forecast series and one cache entry.
- The free Open-Meteo tier allows ~600 locations a minute. A request with more
  than ``MAX_LOCATIONS`` distinct cells uses a coarser cell (0.2°, 0.3°, ...) until
  it fits. Coarse cells are multiples of 0.1°, so cache entries are still shared.
- Many locations go in one request (chunks of ``CHUNK_SIZE``); chunks run in
  parallel threads.
- The cache holds 24 hourly values per (grid cell, UTC date) for an hour, which
  roughly matches how often forecast models update.
- A failed chunk doesn't fail the whole request: its points have no data, and the
  caller marks them unknown. If every chunk fails, ``UpstreamUnavailable`` is raised.

Units requested: wind in mph, rain and snowfall in inches. The spike confirmed that
``precipitation_unit=inch`` also converts ``snowfall`` (cm → inch). Each hourly
value is the total for the preceding hour, i.e. a rate in in/hr.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

import httpx
from django.core.cache import cache

from trips.domain import LatLon, WeatherSample
from trips.errors import UpstreamUnavailable
from trips.services.http import make_client, request

logger = logging.getLogger(__name__)

GRID_DEG = 0.1
MAX_CELL_DEG = 1.0
MAX_LOCATIONS = 250  # per request; a plan plus its heatmap stays under ~600/min
CHUNK_SIZE = 100
MAX_WORKERS = 4
CACHE_TTL_S = 3600
FORECAST_DAYS = 16  # Open-Meteo forecast horizon, including today
HOURLY_VARS = ("wind_speed_10m", "wind_gusts_10m", "rain", "snowfall")

GridKey = tuple[float, float]
# One UTC day of hourly values per variable: {"wind_speed_10m": [24 floats|None], ...}
DaySeries = dict[str, list[float | None]]


def grid_key(point: LatLon, cell_deg: float = GRID_DEG) -> GridKey:
    return _norm((round(point.lat / cell_deg) * cell_deg, round(point.lon / cell_deg) * cell_deg))


def choose_cell(points: Sequence[LatLon], max_locations: int | None = None) -> float:
    """Finest cell size (a multiple of 0.1°) that keeps distinct cells within the budget."""
    max_locations = MAX_LOCATIONS if max_locations is None else max_locations
    cell = GRID_DEG
    while cell < MAX_CELL_DEG and len({grid_key(p, cell) for p in points}) > max_locations:
        cell = round(cell + GRID_DEG, 1)
    return cell


def _norm(key: GridKey) -> GridKey:
    # Avoid float noise like 41.900000000000006 in cache keys and API params.
    return (round(key[0], 1), round(key[1], 1))


def forecast_horizon_end(now: datetime) -> datetime:
    """Latest time a forecast is available for (end of the last forecast day, UTC)."""
    today = now.astimezone(UTC).date()
    return datetime.combine(today + timedelta(days=FORECAST_DAYS), datetime.min.time(), UTC)


def nearest_hour(t: datetime) -> datetime:
    t = t.astimezone(UTC)
    floor = t.replace(minute=0, second=0, microsecond=0)
    return floor + timedelta(hours=1) if t - floor >= timedelta(minutes=30) else floor


@dataclass
class WeatherGrid:
    """Forecast series for many grid cells; look up conditions at any point and time."""

    start: datetime  # UTC midnight of the first day
    series: dict[GridKey, dict[str, list[float | None]]]
    failed: bool = False
    cell_deg: float = GRID_DEG

    def sample(self, point: LatLon, at: datetime) -> WeatherSample | None:
        values = self.series.get(grid_key(point, self.cell_deg))
        if values is None:
            return None
        hour = nearest_hour(at)
        idx = int((hour - self.start).total_seconds() // 3600)
        wind_series = values["wind_speed_10m"]
        if not 0 <= idx < len(wind_series) or wind_series[idx] is None:
            return None
        wind = float(wind_series[idx])
        gust = values["wind_gusts_10m"][idx]
        return WeatherSample(
            time=hour,
            wind_mph=wind,
            gust_mph=float(gust) if gust is not None else wind,
            rain_in_hr=float(values["rain"][idx] or 0.0),
            snow_in_hr=float(values["snowfall"][idx] or 0.0),
        )


class WeatherProvider(Protocol):
    def grid(self, points: Iterable[LatLon], start: datetime, end: datetime) -> WeatherGrid: ...


class OpenMeteoWeather:
    def __init__(self, base_url: str, client: httpx.Client | None = None) -> None:
        self.url = f"{base_url.rstrip('/')}/forecast"
        self.client = client or make_client(timeout_s=15.0)

    def grid(self, points: Iterable[LatLon], start: datetime, end: datetime) -> WeatherGrid:
        """Hourly series covering ``start``..``end`` (UTC days) for every point's grid cell."""
        # +1 h: a time late in the last hour rounds up to the next hour (maybe next day).
        days = _days(start, end + timedelta(hours=1))
        points = list(points)
        cell = choose_cell(points)
        if cell > GRID_DEG:
            logger.info("Weather grid coarsened to %.1f° for %d points", cell, len(points))
        keys = sorted({grid_key(p, cell) for p in points})
        per_day = self._cached(keys, days)

        missing = [k for k in keys if any((k, d) not in per_day for d in days)]
        failed = False
        if missing:
            fetched, failed_chunks, total_chunks = self._fetch(missing, days[0], days[-1])
            per_day.update(fetched)
            cache.set_many({_cache_key(k, d): v for (k, d), v in fetched.items()}, CACHE_TTL_S)
            if total_chunks and failed_chunks == total_chunks:
                raise UpstreamUnavailable("The weather service is unavailable. Please try again.")
            failed = failed_chunks > 0

        series: dict[GridKey, dict[str, list[float | None]]] = {}
        for k in keys:
            if all((k, d) in per_day for d in days):
                series[k] = {
                    var: [v for d in days for v in per_day[(k, d)][var]] for var in HOURLY_VARS
                }
        start_dt = datetime.combine(days[0], datetime.min.time(), UTC)
        return WeatherGrid(start=start_dt, series=series, failed=failed, cell_deg=cell)

    def _cached(self, keys: Sequence[GridKey], days: Sequence[date]) -> dict:
        wanted = {_cache_key(k, d): (k, d) for k in keys for d in days}
        found = cache.get_many(list(wanted))
        return {wanted[ck]: v for ck, v in found.items()}

    def _fetch(
        self, keys: Sequence[GridKey], first: date, last: date
    ) -> tuple[dict[tuple[GridKey, date], DaySeries], int, int]:
        chunks = [keys[i : i + CHUNK_SIZE] for i in range(0, len(keys), CHUNK_SIZE)]
        results: dict[tuple[GridKey, date], DaySeries] = {}
        failed = 0
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            for chunk_result in pool.map(lambda c: self._fetch_chunk(c, first, last), chunks):
                if chunk_result is None:
                    failed += 1
                else:
                    results.update(chunk_result)
        return results, failed, len(chunks)

    def _fetch_chunk(
        self, keys: Sequence[GridKey], first: date, last: date
    ) -> dict[tuple[GridKey, date], DaySeries] | None:
        params = {
            "latitude": ",".join(f"{k[0]:.1f}" for k in keys),
            "longitude": ",".join(f"{k[1]:.1f}" for k in keys),
            "hourly": ",".join(HOURLY_VARS),
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "start_date": first.isoformat(),
            "end_date": last.isoformat(),
        }
        try:
            response = request(
                self.client, "GET", self.url, service="Weather service", params=params
            )
        except UpstreamUnavailable:
            logger.warning("Open-Meteo chunk of %d locations failed", len(keys))
            return None
        if response.status_code != 200:
            logger.warning("Open-Meteo returned %d: %s", response.status_code, response.text[:200])
            return None

        payload = response.json()
        locations = payload if isinstance(payload, list) else [payload]
        if len(locations) != len(keys):
            logger.warning("Open-Meteo returned %d locations for %d", len(locations), len(keys))
            return None
        out: dict[tuple[GridKey, date], DaySeries] = {}
        for key, loc in zip(keys, locations, strict=True):
            hourly = loc["hourly"]
            times = [datetime.fromisoformat(t).date() for t in hourly["time"]]
            for day in sorted(set(times)):
                idx = [i for i, t in enumerate(times) if t == day]
                out[(key, day)] = {var: [hourly[var][i] for i in idx] for var in HOURLY_VARS}
        return out


def _days(start: datetime, end: datetime) -> list[date]:
    first = start.astimezone(UTC).date()
    last = end.astimezone(UTC).date()
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def _cache_key(key: GridKey, day: date) -> str:
    return f"wx:v1:{key[0]:.1f}:{key[1]:.1f}:{day.isoformat()}"

"""Test doubles for the provider protocols (no network)."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime

from trips.domain import LatLon, RouteCandidate, RouteStep, WeatherSample
from trips.services.sampling import cumulative_distances
from trips.services.weather import nearest_hour

Conditions = Callable[[LatLon, datetime], WeatherSample | None]


def calm(point: LatLon, at: datetime) -> WeatherSample:
    return WeatherSample(time=at, wind_mph=5, gust_mph=8, rain_in_hr=0, snow_in_hr=0)


def straight_route(
    start: LatLon, end: LatLon, n: int = 50, mph: float = 50.0, label: str = ""
) -> RouteCandidate:
    """A straight-line route at constant speed, one step per segment."""
    return polyline_route([start, end], n_per_leg=n, mph=mph, label=label)


def polyline_route(
    waypoints: list[LatLon], n_per_leg: int = 50, mph: float = 50.0, label: str = ""
) -> RouteCandidate:
    """A route through ``waypoints`` (straight legs) at constant speed."""
    pts: list[LatLon] = [waypoints[0]]
    for a, b in itertools.pairwise(waypoints):
        for i in range(1, n_per_leg):
            t = i / (n_per_leg - 1)
            pts.append(LatLon(a.lat + (b.lat - a.lat) * t, a.lon + (b.lon - a.lon) * t))
    n = len(pts)
    cum = cumulative_distances(pts)
    steps = tuple(
        RouteStep(i, i + 1, (cum[i + 1] - cum[i]) / mph * 3600, cum[i + 1] - cum[i], name=label)
        for i in range(n - 1)
    )
    return RouteCandidate(
        geometry=tuple(pts),
        distance_mi=cum[-1],
        duration_s=cum[-1] / mph * 3600,
        steps=steps,
        label=label,
    )


@dataclass
class FakeRouter:
    candidates: list[RouteCandidate]
    calls: list[tuple[LatLon, LatLon]] = field(default_factory=list)

    def routes(self, origin: LatLon, destination: LatLon, count: int = 3) -> list[RouteCandidate]:
        self.calls.append((origin, destination))
        return self.candidates[:count]


@dataclass
class FakeGrid:
    conditions: Conditions
    failed: bool = False
    cell_deg: float = 0.1

    def sample(self, point: LatLon, at: datetime) -> WeatherSample | None:
        return self.conditions(point, nearest_hour(at))


@dataclass
class FakeWeather:
    conditions: Conditions = calm
    failed: bool = False
    cell_deg: float = 0.1
    requests: list[tuple[int, datetime, datetime]] = field(default_factory=list)

    def grid(self, points: Iterable[LatLon], start: datetime, end: datetime) -> FakeGrid:
        self.requests.append((len(list(points)), start, end))
        return FakeGrid(self.conditions, self.failed, self.cell_deg)

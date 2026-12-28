"""Domain types shared by the trip-planning services.

Pure dataclasses and enums: no Django, no I/O. Units are imperial throughout
(miles, mph, inches per hour, pounds); times are timezone-aware UTC datetimes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum


class RiskLevel(IntEnum):
    """Ordered risk levels. The integer value doubles as the averaging score (spec 5.1)."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def key(self) -> str:
        """Stable API identifier, e.g. ``"no_travel"``."""
        return self.name.lower()

    @property
    def label(self) -> str:
        """Human-readable name, e.g. ``"No Travel"``."""
        return self.name.replace("_", " ").title()


@dataclass(frozen=True, slots=True)
class LatLon:
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class RouteStep:
    """A routing-provider step: covers geometry vertices ``start_index..end_index``."""

    start_index: int
    end_index: int
    duration_s: float
    distance_mi: float
    name: str = ""


@dataclass(frozen=True, slots=True)
class RouteCandidate:
    """A route as returned by a routing provider, normalized."""

    geometry: tuple[LatLon, ...]
    distance_mi: float
    duration_s: float
    steps: tuple[RouteStep, ...]
    label: str = ""
    is_generated_alternative: bool = False


@dataclass(frozen=True, slots=True)
class WeatherSample:
    """Forecast conditions for one place and hour."""

    time: datetime
    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True, slots=True)
class CheckpointRisk:
    level: RiskLevel
    wind_level: RiskLevel
    rain_level: RiskLevel
    snow_level: RiskLevel
    load_rule_applied: str | None
    reason: str


@dataclass(frozen=True, slots=True)
class Checkpoint:
    index: int
    mile: float
    point: LatLon
    eta: datetime
    weather: WeatherSample | None = None
    risk: CheckpointRisk | None = None


@dataclass(frozen=True, slots=True)
class RouteSummary:
    level_miles: dict[RiskLevel, float]
    unknown_miles: float
    avg_risk_score: float | None
    max_level: RiskLevel | None

    def miles(self, level: RiskLevel) -> float:
        return self.level_miles.get(level, 0.0)


@dataclass(frozen=True, slots=True)
class RankInput:
    """What the ranking needs to know about one route."""

    route_id: str
    summary: RouteSummary
    duration_s: float


@dataclass(frozen=True, slots=True)
class Ranking:
    order: tuple[str, ...]
    reason: str
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def recommended_id(self) -> str:
        return self.order[0]

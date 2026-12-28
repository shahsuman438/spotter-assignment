"""Trip planning: routes → checkpoints and ETAs → weather → risk → ranking.

``plan_trip`` returns the JSON-ready payload described in spec section 10.
Providers are passed in, so tests can use fakes.
"""

from __future__ import annotations

import string
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from django.utils import timezone

from trips.domain import Checkpoint, LatLon, RankInput, RouteCandidate, RouteSummary
from trips.errors import NoRoute, OutsideForecastHorizon
from trips.services import recommendation, risk
from trips.services.geocoding import Place
from trips.services.geometry import simplify_indices
from trips.services.routing import Router
from trips.services.sampling import build_checkpoints
from trips.services.weather import GRID_DEG, WeatherProvider, forecast_horizon_end

DISPLAY_TOLERANCE_DEG = 0.0005  # ~50 m: invisible at any useful zoom, removes most vertices


@dataclass(frozen=True, slots=True)
class TripRequest:
    origin: Place
    destination: Place
    departure: datetime
    load_lb: int
    interval_mi: int


@dataclass(frozen=True, slots=True)
class PlannedRoute:
    id: str
    candidate: RouteCandidate
    label: str
    checkpoints: tuple[Checkpoint, ...]
    vertex_offsets_s: tuple[float, ...]
    summary: RouteSummary


def plan_trip(
    req: TripRequest,
    router: Router,
    weather: WeatherProvider,
    now: datetime | None = None,
) -> dict:
    now = now or timezone.now()
    origin = LatLon(req.origin.lat, req.origin.lon)
    destination = LatLon(req.destination.lat, req.destination.lon)

    candidates = router.routes(origin, destination, count=3)
    if not candidates:
        raise NoRoute("No truck route was found between these places.")

    sampled = [build_checkpoints(c, req.departure, req.interval_mi) for c in candidates]
    latest_eta = max(cps[-1].eta for cps, _ in sampled)
    horizon = forecast_horizon_end(now)
    if latest_eta > horizon:
        raise OutsideForecastHorizon(
            f"The trip would end after the last available forecast ({horizon:%b %d, %H:%M} UTC). "
            "Choose an earlier departure.",
            field="departure_time",
        )

    grid = weather.grid(
        (cp.point for cps, _ in sampled for cp in cps), start=req.departure, end=latest_eta
    )

    routes: list[PlannedRoute] = []
    labels = _unique_labels(candidates)
    for route_id, candidate, label, (checkpoints, offsets) in zip(
        string.ascii_uppercase, candidates, labels, sampled, strict=False
    ):
        assessed = []
        for cp in checkpoints:
            sample = grid.sample(cp.point, cp.eta)
            assessed.append(
                replace(
                    cp, weather=sample, risk=risk.assess(sample, req.load_lb) if sample else None
                )
            )
        routes.append(
            PlannedRoute(
                id=route_id,
                candidate=candidate,
                label=label,
                checkpoints=tuple(assessed),
                vertex_offsets_s=tuple(offsets),
                summary=recommendation.summarize(assessed),
            )
        )

    ranking = recommendation.rank(
        [RankInput(r.id, r.summary, r.candidate.duration_s) for r in routes],
        labels={r.id: r.label for r in routes},
    )
    warnings = list(ranking.warnings)
    if len(routes) < 3:
        warnings.append(f"Only {len(routes)} distinct route(s) could be found for this trip.")
    if grid.cell_deg > GRID_DEG:
        warnings.append(
            f"Long trip: weather was looked up on a {grid.cell_deg:.1f}° grid "
            f"(about {grid.cell_deg * 69:.0f} mi) to stay within the forecast service's limits."
        )

    rank_of = {route_id: i + 1 for i, route_id in enumerate(ranking.order)}
    return {
        "recommended_route_id": ranking.recommended_id,
        "recommendation_reason": ranking.reason,
        "departure_time": req.departure.isoformat(timespec="seconds"),
        "load_weight_lb": req.load_lb,
        "sample_interval_mi": req.interval_mi,
        "origin": _place(req.origin),
        "destination": _place(req.destination),
        "routes": [_route_payload(r, req.departure, rank_of[r.id]) for r in routes],
        "warnings": warnings,
    }


def _unique_labels(candidates: list[RouteCandidate]) -> list[str]:
    labels = []
    for i, c in enumerate(candidates):
        label = c.label or f"Route {string.ascii_uppercase[i]}"
        if label in labels:
            label = f"{label} ({string.ascii_uppercase[i]})"
        labels.append(label)
    return labels


def _place(p: Place) -> dict:
    return {"label": p.label, "lat": p.lat, "lon": p.lon}


def _route_payload(route: PlannedRoute, departure: datetime, rank: int) -> dict:
    c = route.candidate
    keep = simplify_indices(c.geometry, DISPLAY_TOLERANCE_DEG)
    s = route.summary
    return {
        "id": route.id,
        "label": route.label,
        "is_generated_alternative": c.is_generated_alternative,
        # [[lon, lat], ...] (GeoJSON order) with the matching seconds-from-departure.
        "geometry": [[round(c.geometry[i].lon, 5), round(c.geometry[i].lat, 5)] for i in keep],
        "vertex_offsets_s": [round(route.vertex_offsets_s[i]) for i in keep],
        "distance_mi": round(c.distance_mi, 1),
        "duration_s": round(c.duration_s),
        "arrival_time": (departure + timedelta(seconds=c.duration_s)).isoformat(timespec="seconds"),
        "summary": {
            "level_miles": {level.key: round(miles, 1) for level, miles in s.level_miles.items()},
            "unknown_miles": round(s.unknown_miles, 1),
            "avg_risk_score": None if s.avg_risk_score is None else round(s.avg_risk_score, 3),
            "max_level": s.max_level.key if s.max_level is not None else None,
            "rank": rank,
        },
        "checkpoints": [_checkpoint_payload(cp) for cp in route.checkpoints],
    }


def _checkpoint_payload(cp: Checkpoint) -> dict:
    w, r = cp.weather, cp.risk
    return {
        "index": cp.index,
        "mile": round(cp.mile, 1),
        "lat": round(cp.point.lat, 5),
        "lon": round(cp.point.lon, 5),
        "eta": cp.eta.isoformat(timespec="seconds"),
        "weather": None
        if w is None
        else {
            "wind_mph": round(w.wind_mph, 1),
            "gust_mph": round(w.gust_mph, 1),
            "rain_in_hr": round(w.rain_in_hr, 3),
            "snow_in_hr": round(w.snow_in_hr, 3),
            "forecast_hour": w.time.isoformat(timespec="seconds"),
        },
        "levels": None
        if r is None
        else {"wind": r.wind_level.key, "rain": r.rain_level.key, "snow": r.snow_level.key},
        "load_rule_applied": r.load_rule_applied if r else None,
        "level": r.level.key if r else None,
        "reason": r.reason if r else "Weather data unavailable for this checkpoint.",
    }

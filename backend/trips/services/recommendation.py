"""Route summaries and recommendation (spec section 6). Pure functions.

Ranking is lexicographic, best first:
    1. fewest No Travel miles   (not in the PDF; added as the strictest level, spec 6.1)
    2. fewest Severe miles
    3. fewest High miles
    4. lowest average risk score (distance-weighted)
    5. shortest travel time
Miles are rounded to 0.1 and the average to 2 decimals before comparing, so floating
point noise never decides the order.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from trips.domain import Checkpoint, Ranking, RankInput, RiskLevel, RouteSummary

CRITERIA = (
    "fewest No Travel miles",
    "fewest Severe miles",
    "fewest High miles",
    "lowest average risk",
    "shortest travel time",
)


def attribute_miles(miles: Sequence[float]) -> list[float]:
    """Length of road each checkpoint stands for (spec 6.2).

    A checkpoint covers half the gap to its neighbours on each side; the origin and
    destination cover only the inner half-gap. The lengths add up to the route length.
    """
    n = len(miles)
    out = []
    for i in range(n):
        left = (miles[i] - miles[i - 1]) / 2 if i > 0 else 0.0
        right = (miles[i + 1] - miles[i]) / 2 if i < n - 1 else 0.0
        out.append(left + right)
    return out


def summarize(checkpoints: Sequence[Checkpoint]) -> RouteSummary:
    """Miles per risk level and the distance-weighted average risk score.

    Checkpoints without a risk (weather unavailable) count as ``unknown_miles`` and
    are left out of the average.
    """
    weights = attribute_miles([c.mile for c in checkpoints])
    level_miles = {level: 0.0 for level in RiskLevel}
    unknown = 0.0
    weighted_score = 0.0
    for cp, w in zip(checkpoints, weights, strict=True):
        if cp.risk is None:
            unknown += w
            continue
        level_miles[cp.risk.level] += w
        weighted_score += int(cp.risk.level) * w

    known = sum(level_miles.values())
    known_levels = [cp.risk.level for cp in checkpoints if cp.risk is not None]
    return RouteSummary(
        level_miles=level_miles,
        unknown_miles=unknown,
        avg_risk_score=weighted_score / known if known > 0 else None,
        max_level=max(known_levels) if known_levels else None,
    )


def sort_key(route: RankInput) -> tuple[float, float, float, float, float]:
    s = route.summary
    avg = s.avg_risk_score if s.avg_risk_score is not None else float("inf")
    return (
        round(s.miles(RiskLevel.NO_TRAVEL), 1),
        round(s.miles(RiskLevel.SEVERE), 1),
        round(s.miles(RiskLevel.HIGH), 1),
        round(avg, 2),
        route.duration_s,
    )


def rank(routes: Sequence[RankInput], labels: dict[str, str] | None = None) -> Ranking:
    """Order routes best-first and explain why the winner won."""
    if not routes:
        raise ValueError("rank() needs at least one route")
    ordered = sorted(routes, key=sort_key)  # stable: provider order breaks exact ties
    names = labels or {}

    def name(r: RankInput) -> str:
        return names.get(r.route_id, f"Route {r.route_id}")

    best = ordered[0]
    warnings: list[str] = []
    if best.summary.miles(RiskLevel.NO_TRAVEL) > 0:
        warnings.append(
            "Every route crosses No Travel conditions. The recommended route has the "
            "fewest No Travel miles, but it is not safe to travel as planned."
        )
    if any(r.summary.unknown_miles > 0 for r in routes):
        warnings.append("Weather was unavailable for some checkpoints; their miles are unrated.")

    return Ranking(
        order=tuple(r.route_id for r in ordered),
        reason=_explain(ordered, name),
        warnings=tuple(warnings),
    )


def _explain(ordered: Sequence[RankInput], name: Callable[[RankInput], str]) -> str:
    best = ordered[0]
    if len(ordered) == 1:
        return f"{name(best)} is the only route available."
    runner = ordered[1]
    best_key, runner_key = sort_key(best), sort_key(runner)
    for i, criterion in enumerate(CRITERIA):
        if best_key[i] != runner_key[i]:
            return (
                f"{name(best)} has the {criterion} "
                f"({_fmt(i, best_key[i])} vs {_fmt(i, runner_key[i])} for {name(runner)})"
                + (", with earlier criteria tied." if i > 0 else ".")
            )
    return f"{name(best)} and {name(runner)} are equivalent on every criterion."


def _fmt(criterion_index: int, value: float) -> str:
    if criterion_index <= 2:
        return f"{value:.1f} mi"
    if criterion_index == 3:
        return "n/a" if value == float("inf") else f"{value:.2f}"
    hours, rem = divmod(round(value), 3600)
    return f"{hours}h {rem // 60:02d}m"

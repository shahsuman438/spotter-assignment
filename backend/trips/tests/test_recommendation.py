from datetime import UTC, datetime

import pytest

from trips.domain import Checkpoint, CheckpointRisk, LatLon, RankInput, RiskLevel, RouteSummary
from trips.services.recommendation import attribute_miles, rank, summarize

R = RiskLevel
T = datetime(2026, 12, 17, 8, tzinfo=UTC)


def cp(mile: float, level: RiskLevel | None, index: int = 0) -> Checkpoint:
    risk = (
        None
        if level is None
        else CheckpointRisk(level, level, R.LOW, R.LOW, load_rule_applied=None, reason="")
    )
    return Checkpoint(index=index, mile=mile, point=LatLon(0, 0), eta=T, risk=risk)


def summary(no_travel=0.0, severe=0.0, high=0.0, avg=0.0, unknown=0.0) -> RouteSummary:
    return RouteSummary(
        level_miles={
            R.LOW: 0.0,
            R.MODERATE: 0.0,
            R.HIGH: high,
            R.SEVERE: severe,
            R.NO_TRAVEL: no_travel,
        },
        unknown_miles=unknown,
        avg_risk_score=avg,
        max_level=R.LOW,
    )


def test_attribute_miles_centered_and_sums_to_total():
    miles = [0, 25, 50, 75, 90]
    weights = attribute_miles(miles)
    assert weights == pytest.approx([12.5, 25, 25, 20, 7.5])
    assert sum(weights) == pytest.approx(90)


def test_attribute_miles_single_segment():
    assert attribute_miles([0, 5]) == pytest.approx([2.5, 2.5])


def test_summarize_levels_and_weighted_average():
    checkpoints = [cp(0, R.LOW), cp(25, R.SEVERE), cp(50, R.LOW), cp(75, R.HIGH), cp(100, R.LOW)]
    s = summarize(checkpoints)
    assert s.miles(R.SEVERE) == pytest.approx(25)
    assert s.miles(R.HIGH) == pytest.approx(25)
    assert s.miles(R.LOW) == pytest.approx(50)
    # (3*25 + 2*25) / 100
    assert s.avg_risk_score == pytest.approx(1.25)
    assert s.max_level == R.SEVERE
    assert s.unknown_miles == 0


def test_summarize_unknown_weather_excluded_from_average():
    s = summarize([cp(0, R.HIGH), cp(50, None), cp(100, R.HIGH)])
    assert s.unknown_miles == pytest.approx(50)
    assert s.avg_risk_score == pytest.approx(2.0)


def test_summarize_all_unknown():
    s = summarize([cp(0, None), cp(10, None)])
    assert s.avg_risk_score is None
    assert s.max_level is None


def ri(route_id, duration=3600.0, **kw) -> RankInput:
    return RankInput(route_id=route_id, summary=summary(**kw), duration_s=duration)


@pytest.mark.parametrize(
    ("worse", "better", "phrase"),
    [
        # Each case: earlier criteria tie, this criterion decides.
        (dict(no_travel=10), dict(no_travel=0, severe=500), "fewest No Travel miles"),
        (dict(severe=25), dict(severe=0, high=500), "fewest Severe miles"),
        (dict(high=50), dict(high=25, avg=3.0), "fewest High miles"),
        (dict(avg=0.8), dict(avg=0.3), "lowest average risk"),
    ],
)
def test_each_criterion_decides_when_earlier_ones_tie(worse, better, phrase):
    # The worse route is also faster, so travel time must not win.
    ranking = rank([ri("A", duration=1000, **worse), ri("B", duration=9000, **better)])
    assert ranking.order == ("B", "A")
    assert phrase in ranking.reason


def test_travel_time_breaks_full_risk_tie():
    ranking = rank([ri("A", duration=7200), ri("B", duration=3600)])
    assert ranking.order == ("B", "A")
    assert "shortest travel time" in ranking.reason
    assert "1h 00m vs 2h 00m" in ranking.reason


def test_rounding_ignores_float_noise():
    # 25.04 and 25.0 both round to 25.0 Severe miles -> travel time decides.
    ranking = rank([ri("A", severe=25.04, duration=100), ri("B", severe=25.0, duration=200)])
    assert ranking.recommended_id == "A"


def test_no_travel_warning_when_every_route_has_it():
    ranking = rank([ri("A", no_travel=5), ri("B", no_travel=10)])
    assert ranking.recommended_id == "A"
    assert any("No Travel" in w for w in ranking.warnings)


def test_no_warning_when_a_safe_route_exists():
    ranking = rank([ri("A", no_travel=5), ri("B")])
    assert ranking.recommended_id == "B"
    assert ranking.warnings == ()


def test_unknown_average_ranks_after_known():
    all_unknown = RouteSummary(
        summary().level_miles, unknown_miles=10, avg_risk_score=None, max_level=None
    )
    unknown = RankInput("A", all_unknown, duration_s=100)
    ranking = rank([unknown, ri("B", avg=2.0, duration=500)])
    assert ranking.order == ("B", "A")
    assert any("unavailable" in w for w in ranking.warnings)


def test_single_route():
    ranking = rank([ri("A")])
    assert ranking.order == ("A",)
    assert "only route" in ranking.reason


def test_labels_used_in_reason():
    ranking = rank([ri("A", severe=10), ri("B")], labels={"A": "Via I-80", "B": "Via I-70"})
    assert ranking.reason.startswith("Via I-70 has the fewest Severe miles")


def test_rank_requires_routes():
    with pytest.raises(ValueError):
        rank([])

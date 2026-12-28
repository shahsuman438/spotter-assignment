from datetime import UTC, datetime

import pytest

from trips.domain import RiskLevel as R
from trips.domain import WeatherSample
from trips.services.risk import (
    apply_load_rules,
    assess,
    classify_rain,
    classify_snow,
    classify_wind,
)

T = datetime(2026, 12, 17, 8, tzinfo=UTC)


def weather(wind=0.0, rain=0.0, snow=0.0, gust=0.0) -> WeatherSample:
    return WeatherSample(time=T, wind_mph=wind, gust_mph=gust, rain_in_hr=rain, snow_in_hr=snow)


@pytest.mark.parametrize(
    ("mph", "level"),
    [
        (0, R.LOW),
        (24.9, R.LOW),
        (25, R.MODERATE),
        (34.9, R.MODERATE),
        (35, R.HIGH),
        (44.9, R.HIGH),
        (45, R.SEVERE),
        (54.9, R.SEVERE),
        (55, R.NO_TRAVEL),
        (80, R.NO_TRAVEL),
    ],
)
def test_wind_thresholds(mph, level):
    assert classify_wind(mph) == level


@pytest.mark.parametrize(
    ("in_hr", "level"),
    [
        (0, R.LOW),
        (0.0999, R.LOW),
        (0.10, R.MODERATE),
        (0.2499, R.MODERATE),
        (0.25, R.HIGH),
        (0.4999, R.HIGH),
        (0.50, R.SEVERE),
        (1.00, R.SEVERE),  # PDF: No Travel is strictly ">1.00"
        (1.0001, R.NO_TRAVEL),
    ],
)
def test_rain_thresholds(in_hr, level):
    assert classify_rain(in_hr) == level


@pytest.mark.parametrize(
    ("in_hr", "level"),
    [
        (0, R.LOW),
        (0.49, R.LOW),
        (0.5, R.MODERATE),
        (0.99, R.MODERATE),
        (1.0, R.HIGH),
        (1.99, R.HIGH),
        (2.0, R.SEVERE),
        (3.0, R.SEVERE),  # PDF: No Travel is strictly ">3.0"
        (3.01, R.NO_TRAVEL),
    ],
)
def test_snow_thresholds(in_hr, level):
    assert classify_snow(in_hr) == level


@pytest.mark.parametrize(
    ("mph", "load", "level", "rule_applied"),
    [
        # >= 55 mph: No Travel for any load (base table, not a load rule)
        (55, 1_000, R.NO_TRAVEL, False),
        # 45–54 mph + > 30,000 lb -> No Travel
        (45, 30_000, R.SEVERE, False),
        (45, 30_001, R.NO_TRAVEL, True),
        (54.9, 30_001, R.NO_TRAVEL, True),
        # 35–44 mph + > 40,000 lb -> Severe
        (35, 40_000, R.HIGH, False),
        (35, 40_001, R.SEVERE, True),
        (44.9, 80_000, R.SEVERE, True),
        # Below 35 mph, load never matters
        (34.9, 80_000, R.MODERATE, False),
        # 35,000 lb at 40 mph: over 30k, but that rule needs 45+ mph; under 40k -> stays High
        (40, 35_000, R.HIGH, False),
    ],
)
def test_load_rules(mph, load, level, rule_applied):
    result, rule = apply_load_rules(mph, load)
    assert result == level
    assert (rule is not None) == rule_applied


def test_assess_takes_worst_condition():
    risk = assess(weather(wind=10, rain=0.3, snow=0.6), load_lb=20_000)
    assert risk.level == R.HIGH
    assert (risk.wind_level, risk.rain_level, risk.snow_level) == (R.LOW, R.HIGH, R.MODERATE)
    assert risk.reason == "High: rain 0.30 in/hr."


def test_assess_load_rule_raises_wind_and_is_explained():
    risk = assess(weather(wind=38), load_lb=42_000)
    assert risk.level == R.SEVERE
    assert risk.load_rule_applied is not None
    assert "40,000 lb" in risk.load_rule_applied
    assert "raised by load rule" in risk.reason


def test_assess_low_everywhere():
    risk = assess(weather(wind=5, rain=0.01), load_lb=10_000)
    assert risk.level == R.LOW
    assert risk.reason == "All conditions low."


def test_assess_lists_every_factor_at_the_final_level():
    risk = assess(weather(wind=36, rain=0.3), load_lb=10_000)
    assert risk.level == R.HIGH
    assert "wind 36 mph" in risk.reason
    assert "rain 0.30 in/hr" in risk.reason


def test_gusts_do_not_affect_classification():
    risk = assess(weather(wind=10, gust=70), load_lb=80_000)
    assert risk.level == R.LOW

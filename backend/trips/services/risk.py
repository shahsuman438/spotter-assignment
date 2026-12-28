"""Weather risk classification (spec section 5). Pure functions, no I/O.

Each condition has an ascending table of ``(upper_bound, upper_inclusive, level)``
bands; a value above the last band is No Travel. Encoding the PDF's table as data
keeps the boundary rules (spec 5.2) visible in one place:

- a shared endpoint belongs to the *higher* level (wind 25 is Moderate),
- except the No Travel edge for rain and snow, which the PDF states as strictly
  greater (">1.00", ">3.0"), so rain 1.00 and snow 3.0 are still Severe.
"""

from __future__ import annotations

from trips.domain import CheckpointRisk, RiskLevel, WeatherSample

Band = tuple[float, bool, RiskLevel]

WIND_BANDS_MPH: tuple[Band, ...] = (
    (25.0, False, RiskLevel.LOW),
    (35.0, False, RiskLevel.MODERATE),
    (45.0, False, RiskLevel.HIGH),
    (55.0, False, RiskLevel.SEVERE),
)
RAIN_BANDS_IN_HR: tuple[Band, ...] = (
    (0.10, False, RiskLevel.LOW),
    (0.25, False, RiskLevel.MODERATE),
    (0.50, False, RiskLevel.HIGH),
    (1.00, True, RiskLevel.SEVERE),
)
SNOW_BANDS_IN_HR: tuple[Band, ...] = (
    (0.5, False, RiskLevel.LOW),
    (1.0, False, RiskLevel.MODERATE),
    (2.0, False, RiskLevel.HIGH),
    (3.0, True, RiskLevel.SEVERE),
)

# Load rules (spec 5.3): (wind range [min, max), load must be strictly greater than, result).
# Wind >= 55 mph is already No Travel for any load via WIND_BANDS_MPH.
LOAD_RULES: tuple[tuple[float, float, int, RiskLevel], ...] = (
    (45.0, 55.0, 30_000, RiskLevel.NO_TRAVEL),
    (35.0, 45.0, 40_000, RiskLevel.SEVERE),
)


def _classify(value: float, bands: tuple[Band, ...]) -> RiskLevel:
    for upper, inclusive, level in bands:
        if value < upper or (inclusive and value == upper):
            return level
    return RiskLevel.NO_TRAVEL


def classify_wind(mph: float) -> RiskLevel:
    return _classify(mph, WIND_BANDS_MPH)


def classify_rain(in_hr: float) -> RiskLevel:
    return _classify(in_hr, RAIN_BANDS_IN_HR)


def classify_snow(in_hr: float) -> RiskLevel:
    return _classify(in_hr, SNOW_BANDS_IN_HR)


def apply_load_rules(wind_mph: float, load_lb: float) -> tuple[RiskLevel, str | None]:
    """Wind level after load rules, plus a description of the rule that raised it.

    Load rules only ever raise the level, never lower it.
    """
    base = classify_wind(wind_mph)
    for wind_min, wind_max, load_over, result in LOAD_RULES:
        if wind_min <= wind_mph < wind_max and load_lb > load_over and result > base:
            rule = (
                f"wind {wind_min:g}–{wind_max - 1:g} mph with load over {load_over:,} lb "
                f"→ {result.label}"
            )
            return result, rule
    return base, None


def assess(weather: WeatherSample, load_lb: float) -> CheckpointRisk:
    """Checkpoint risk = worst of wind (after load rules), rain and snow (spec 5.4)."""
    wind_level, load_rule = apply_load_rules(weather.wind_mph, load_lb)
    rain_level = classify_rain(weather.rain_in_hr)
    snow_level = classify_snow(weather.snow_in_hr)
    level = max(wind_level, rain_level, snow_level)
    return CheckpointRisk(
        level=level,
        wind_level=wind_level,
        rain_level=rain_level,
        snow_level=snow_level,
        load_rule_applied=load_rule,
        reason=_reason(weather, level, wind_level, rain_level, snow_level, load_rule),
    )


def _reason(
    weather: WeatherSample,
    level: RiskLevel,
    wind_level: RiskLevel,
    rain_level: RiskLevel,
    snow_level: RiskLevel,
    load_rule: str | None,
) -> str:
    if level == RiskLevel.LOW:
        return "All conditions low."
    drivers: list[str] = []
    if wind_level == level:
        wind = f"wind {weather.wind_mph:.0f} mph"
        if load_rule:
            base = classify_wind(weather.wind_mph)
            wind += f" ({base.label}, raised by load rule: {load_rule})"
        drivers.append(wind)
    if rain_level == level:
        drivers.append(f"rain {weather.rain_in_hr:.2f} in/hr")
    if snow_level == level:
        drivers.append(f"snow {weather.snow_in_hr:.2f} in/hr")
    return f"{level.label}: " + "; ".join(drivers) + "."

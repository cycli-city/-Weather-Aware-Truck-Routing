"""Weather-risk classification: the specification's risk table and load rules.

Specification (verbatim)::

    Condition  Low          Moderate    High        Severe      No Travel
    Wind       <25 mph      25–34       35–44       45–54       ≥55 mph
    Rain       <0.10 in/hr  0.10–0.25   0.25–0.50   0.50–1.00   >1.00
    Snow       <0.5 in/hr   0.5–1.0     1.0–2.0     2.0–3.0     >3.0

    Load rules:
    • ≥55 mph → No Travel for any load
    • 45–54 mph + >30,000 lb → No Travel
    • 35–44 mph + >40,000 lb → Severe

Boundary interpretation (the table shares endpoints between adjacent bands, so
the reading is made explicit and pinned by tests):

* **Rain and snow** bands include their *upper* bound. "Low <0.10" puts 0.10 in
  Moderate and "No Travel >1.00" puts 1.00 in Severe; the only reading
  consistent with both ends is that every band includes its upper endpoint, so
  0.25 is Moderate, 0.50 High and 1.00 Severe (likewise 1.0/2.0/3.0 for snow).
* **Wind** bands are integer mph ranges ("25–34", "35–44"). Over real-valued
  speeds they are read as lower-inclusive half-open intervals: [25, 35) is
  Moderate, so 34.9 mph is Moderate and 35.0 mph is High.
* **Load rules** only escalate: the wind level becomes the higher of the table
  level and any matching load rule. "Load" is the cargo weight in pounds, and
  ">30,000 lb" is strict (exactly 30,000 lb does not trigger the rule).

The checkpoint's overall level is the worst of its wind, rain and snow levels.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import IntEnum, StrEnum

import numpy as np
from numpy.typing import ArrayLike, NDArray


class RiskLevel(IntEnum):
    """Ordered risk levels; the integer value doubles as the risk score (0–4)."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def slug(self) -> str:
        return self.name.lower()

    @property
    def label(self) -> str:
        return _LEVEL_LABELS[self]


_LEVEL_LABELS = {
    RiskLevel.LOW: "Low",
    RiskLevel.MODERATE: "Moderate",
    RiskLevel.HIGH: "High",
    RiskLevel.SEVERE: "Severe",
    RiskLevel.NO_TRAVEL: "No Travel",
}


class Hazard(StrEnum):
    WIND = "wind"
    RAIN = "rain"
    SNOW = "snow"


@dataclass(frozen=True, slots=True)
class Threshold:
    """The lower bound at which a measurement enters ``level``."""

    level: RiskLevel
    value: float
    inclusive: bool

    def is_reached_by(self, measurement: float) -> bool:
        return measurement >= self.value if self.inclusive else measurement > self.value


@dataclass(frozen=True, slots=True)
class HazardRule:
    """Maps one weather measurement onto a risk level via ascending thresholds."""

    hazard: Hazard
    unit: str
    thresholds: tuple[Threshold, ...]

    def __post_init__(self) -> None:
        levels = [threshold.level for threshold in self.thresholds]
        values = [threshold.value for threshold in self.thresholds]
        if levels != sorted(set(levels)) or RiskLevel.LOW in levels:
            raise ValueError("Thresholds must have strictly ascending levels above LOW.")
        if values != sorted(values):
            raise ValueError("Threshold values must be ascending.")

    def classify(self, measurement: float) -> RiskLevel:
        if math.isnan(measurement):
            raise ValueError(f"Cannot classify a missing {self.hazard} measurement.")
        level = RiskLevel.LOW
        for threshold in self.thresholds:
            if not threshold.is_reached_by(measurement):
                break
            level = threshold.level
        return level


@dataclass(frozen=True, slots=True)
class LoadRule:
    """Escalates the wind level for loads heavier than ``min_load_lb`` in a wind band.

    The band is ``[min_wind_mph, max_wind_mph)``; ``max_wind_mph=None`` means
    unbounded. ``min_load_lb`` is exclusive (load must be strictly greater);
    ``None`` means the rule applies to any load.
    """

    min_wind_mph: float
    max_wind_mph: float | None
    min_load_lb: float | None
    level: RiskLevel

    def applies_to(self, wind_mph: float, load_lb: float) -> bool:
        in_band = wind_mph >= self.min_wind_mph and (
            self.max_wind_mph is None or wind_mph < self.max_wind_mph
        )
        heavy_enough = self.min_load_lb is None or load_lb > self.min_load_lb
        return in_band and heavy_enough


@dataclass(frozen=True, slots=True)
class RiskRuleset:
    """The complete, injectable rule set (the spec's table plus load rules)."""

    wind: HazardRule
    rain: HazardRule
    snow: HazardRule
    load_rules: tuple[LoadRule, ...]


SPEC_RULESET = RiskRuleset(
    wind=HazardRule(
        Hazard.WIND,
        "mph",
        (
            Threshold(RiskLevel.MODERATE, 25.0, inclusive=True),
            Threshold(RiskLevel.HIGH, 35.0, inclusive=True),
            Threshold(RiskLevel.SEVERE, 45.0, inclusive=True),
            Threshold(RiskLevel.NO_TRAVEL, 55.0, inclusive=True),
        ),
    ),
    rain=HazardRule(
        Hazard.RAIN,
        "in/hr",
        (
            Threshold(RiskLevel.MODERATE, 0.10, inclusive=True),
            Threshold(RiskLevel.HIGH, 0.25, inclusive=False),
            Threshold(RiskLevel.SEVERE, 0.50, inclusive=False),
            Threshold(RiskLevel.NO_TRAVEL, 1.00, inclusive=False),
        ),
    ),
    snow=HazardRule(
        Hazard.SNOW,
        "in/hr",
        (
            Threshold(RiskLevel.MODERATE, 0.5, inclusive=True),
            Threshold(RiskLevel.HIGH, 1.0, inclusive=False),
            Threshold(RiskLevel.SEVERE, 2.0, inclusive=False),
            Threshold(RiskLevel.NO_TRAVEL, 3.0, inclusive=False),
        ),
    ),
    load_rules=(
        LoadRule(min_wind_mph=55.0, max_wind_mph=None, min_load_lb=None, level=RiskLevel.NO_TRAVEL),
        LoadRule(
            min_wind_mph=45.0, max_wind_mph=55.0, min_load_lb=30_000.0, level=RiskLevel.NO_TRAVEL
        ),
        LoadRule(
            min_wind_mph=35.0, max_wind_mph=45.0, min_load_lb=40_000.0, level=RiskLevel.SEVERE
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class HazardAssessment:
    """How one hazard contributed to a checkpoint's risk."""

    hazard: Hazard
    value: float
    level: RiskLevel
    table_level: RiskLevel
    load_rule: LoadRule | None

    @property
    def escalated_by_load(self) -> bool:
        return self.level > self.table_level


@dataclass(frozen=True, slots=True)
class RiskAssessment:
    level: RiskLevel
    wind: HazardAssessment
    rain: HazardAssessment
    snow: HazardAssessment

    @property
    def hazards(self) -> tuple[HazardAssessment, HazardAssessment, HazardAssessment]:
        return (self.wind, self.rain, self.snow)

    @property
    def drivers(self) -> tuple[HazardAssessment, ...]:
        """Hazards responsible for the overall level (empty when the level is Low)."""
        if self.level == RiskLevel.LOW:
            return ()
        return tuple(hazard for hazard in self.hazards if hazard.level == self.level)


def assess_risk(
    *,
    wind_mph: float,
    rain_in_hr: float,
    snow_in_hr: float,
    load_lb: float,
    ruleset: RiskRuleset = SPEC_RULESET,
) -> RiskAssessment:
    """Classify the weather at one checkpoint for a truck carrying ``load_lb``."""
    if math.isnan(load_lb) or load_lb < 0.0:
        raise ValueError("load_lb must be a non-negative number.")

    wind_table_level = ruleset.wind.classify(wind_mph)
    wind_level, applied_rule = wind_table_level, None
    for rule in ruleset.load_rules:
        if rule.applies_to(wind_mph, load_lb) and rule.level > wind_level:
            wind_level, applied_rule = rule.level, rule

    wind = HazardAssessment(Hazard.WIND, wind_mph, wind_level, wind_table_level, applied_rule)
    rain = _assess_table_only(ruleset.rain, rain_in_hr)
    snow = _assess_table_only(ruleset.snow, snow_in_hr)
    overall = max(wind.level, rain.level, snow.level)
    return RiskAssessment(level=overall, wind=wind, rain=rain, snow=snow)


def _assess_table_only(rule: HazardRule, value: float) -> HazardAssessment:
    level = rule.classify(value)
    return HazardAssessment(rule.hazard, value, level, level, load_rule=None)


MISSING_LEVEL = -1


def risk_levels(
    wind_mph: ArrayLike,
    rain_in_hr: ArrayLike,
    snow_in_hr: ArrayLike,
    *,
    load_lb: float,
    ruleset: RiskRuleset = SPEC_RULESET,
) -> NDArray[np.int8]:
    """Vectorized overall risk level for many measurements (``MISSING_LEVEL`` for NaN).

    Evaluates exactly the same rule objects as :func:`assess_risk` (a property
    test asserts the two agree), at numpy speed for heatmap grids.
    """
    wind = np.asarray(wind_mph, dtype=np.float64)
    rain = np.asarray(rain_in_hr, dtype=np.float64)
    snow = np.asarray(snow_in_hr, dtype=np.float64)

    wind_level = _classify_array(ruleset.wind, wind)
    for rule in ruleset.load_rules:
        applies = wind >= rule.min_wind_mph
        if rule.max_wind_mph is not None:
            applies &= wind < rule.max_wind_mph
        if rule.min_load_lb is not None and not load_lb > rule.min_load_lb:
            continue
        wind_level = np.where(applies, np.maximum(wind_level, int(rule.level)), wind_level)

    level = np.maximum(
        wind_level,
        np.maximum(_classify_array(ruleset.rain, rain), _classify_array(ruleset.snow, snow)),
    )
    missing = np.isnan(wind) | np.isnan(rain) | np.isnan(snow)
    return np.where(missing, MISSING_LEVEL, level).astype(np.int8)


def _classify_array(rule: HazardRule, values: NDArray[np.float64]) -> NDArray[np.int8]:
    # Thresholds ascend, so the last one reached is the highest level reached.
    level = np.zeros(values.shape, dtype=np.int8)
    for threshold in rule.thresholds:
        reached = values >= threshold.value if threshold.inclusive else values > threshold.value
        level = np.where(reached, np.int8(threshold.level), level)
    return level

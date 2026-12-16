"""Checkpoint weather + risk, and the route-level risk profile built from them."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from planner.domain.checkpoints import Checkpoint
from planner.domain.geo import LatLon
from planner.domain.risk import SPEC_RULESET, RiskAssessment, RiskLevel, RiskRuleset, assess_risk
from planner.domain.units import meters_to_miles
from planner.domain.weather import WeatherConditions


@dataclass(frozen=True, slots=True)
class CheckpointRisk:
    """A checkpoint with the weather expected there at its ETA and the resulting risk.

    ``conditions``/``assessment`` are ``None`` when no forecast covers the ETA.
    ``forecast_point`` is where the forecast was sampled (see the weather
    service's location budget); it is within a few miles of the checkpoint.
    """

    checkpoint: Checkpoint
    conditions: WeatherConditions | None
    assessment: RiskAssessment | None
    forecast_point: LatLon | None

    @property
    def level(self) -> RiskLevel | None:
        return self.assessment.level if self.assessment else None


def assess_checkpoint(
    checkpoint: Checkpoint,
    conditions: WeatherConditions | None,
    *,
    load_lb: float,
    forecast_point: LatLon | None,
    ruleset: RiskRuleset = SPEC_RULESET,
) -> CheckpointRisk:
    assessment = (
        assess_risk(
            wind_mph=conditions.wind_mph,
            rain_in_hr=conditions.rain_in_hr,
            snow_in_hr=conditions.snow_in_hr,
            load_lb=load_lb,
            ruleset=ruleset,
        )
        if conditions is not None
        else None
    )
    return CheckpointRisk(checkpoint, conditions, assessment, forecast_point)


@dataclass(frozen=True, slots=True)
class RiskProfile:
    """Route-level exposure: how many miles fall in each risk level."""

    miles_by_level: Mapping[RiskLevel, float]
    unknown_miles: float
    average_score: float | None
    max_level: RiskLevel | None

    def miles(self, level: RiskLevel) -> float:
        return self.miles_by_level[level]


def summarize_risk(items: Sequence[CheckpointRisk]) -> RiskProfile:
    """Aggregate checkpoint risks, weighting each by the miles it represents.

    The average is distance-weighted (not per checkpoint), so it is comparable
    between routes of different lengths and checkpoint counts. Miles without a
    forecast are reported separately and excluded from the average.
    """
    meters_by_level = dict.fromkeys(RiskLevel, 0.0)
    unknown_m = weighted_score_m = known_m = 0.0
    max_level: RiskLevel | None = None
    for item in items:
        span = item.checkpoint.span_m
        if item.assessment is None:
            unknown_m += span
            continue
        level = item.assessment.level
        meters_by_level[level] += span
        weighted_score_m += span * int(level)
        known_m += span
        max_level = level if max_level is None else max(max_level, level)

    return RiskProfile(
        miles_by_level=MappingProxyType(
            {level: meters_to_miles(meters) for level, meters in meters_by_level.items()}
        ),
        unknown_miles=meters_to_miles(unknown_m),
        average_score=weighted_score_m / known_m if known_m > 0.0 else None,
        max_level=max_level,
    )

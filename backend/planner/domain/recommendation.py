"""Route recommendation: lexicographic ranking on the specification's priorities.

The specification ranks routes by, in order of priority:

1. fewest Severe miles, 2. fewest High miles, 3. lowest average risk,
4. shortest travel time.

"No Travel" is worse than Severe but the list does not mention it, so it is
placed *above* everything else: a route that crosses No-Travel conditions is
never recommended over one that does not. Comparison is strictly
lexicographic, exactly as specified — a later criterion only breaks ties in all
earlier ones. Values are compared after quantizing to a resolution well below
anything meaningful (0.1 mi, 0.01 risk points, 1 minute) so floating-point noise
can never decide a recommendation. Remaining ties fall back to the route id,
which keeps the result deterministic.

The rationale contrasts the winner with the *fastest* route when that one is
faster ("why not the fastest?" is what a driver asks), otherwise with the
runner-up, and names the first criterion on which the winner is better.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Criterion(StrEnum):
    NO_TRAVEL_MILES = "no_travel_miles"
    SEVERE_MILES = "severe_miles"
    HIGH_MILES = "high_miles"
    AVERAGE_RISK = "average_risk"
    TRAVEL_TIME = "travel_time"


@dataclass(frozen=True, slots=True)
class CriterionSpec:
    criterion: Criterion
    label: str
    unit: str
    resolution: float

    def quantize(self, value: float) -> int:
        return round(value / self.resolution)


NO_TRAVEL_MILES = CriterionSpec(Criterion.NO_TRAVEL_MILES, "No-Travel miles", "mi", 0.1)
SEVERE_MILES = CriterionSpec(Criterion.SEVERE_MILES, "Severe miles", "mi", 0.1)
HIGH_MILES = CriterionSpec(Criterion.HIGH_MILES, "High miles", "mi", 0.1)
AVERAGE_RISK = CriterionSpec(Criterion.AVERAGE_RISK, "Average risk", "score", 0.01)
TRAVEL_TIME = CriterionSpec(Criterion.TRAVEL_TIME, "Travel time", "s", 60.0)

WEATHER_AWARE_CRITERIA = (NO_TRAVEL_MILES, SEVERE_MILES, HIGH_MILES, AVERAGE_RISK, TRAVEL_TIME)
TIME_ONLY_CRITERIA = (TRAVEL_TIME,)


@dataclass(frozen=True, slots=True)
class RouteScore:
    """A route's values for each criterion; risk criteria are absent without weather."""

    route_id: str
    values: Mapping[Criterion, float]


@dataclass(frozen=True, slots=True)
class Recommendation:
    route_id: str
    ranking: tuple[str, ...]
    criteria: tuple[CriterionSpec, ...]
    compared_with: str | None  # the route the rationale contrasts the winner with
    decisive: Criterion | None  # first criterion on which the winner beats that route
    rationale: str
    scores: tuple[RouteScore, ...]  # in ranking order; the decision matrix shown to users

    @property
    def weather_aware(self) -> bool:
        return self.criteria == WEATHER_AWARE_CRITERIA


_COMPARATIVE_PHRASES: Final = {
    Criterion.NO_TRAVEL_MILES: "fewer No-Travel miles",
    Criterion.SEVERE_MILES: "fewer Severe-risk miles",
    Criterion.HIGH_MILES: "fewer High-risk miles",
    Criterion.AVERAGE_RISK: "a lower average risk",
}


def recommend(scores: Sequence[RouteScore]) -> Recommendation:
    """Rank routes and explain the choice in one sentence."""
    if not scores:
        raise ValueError("At least one route is required.")
    if len({score.route_id for score in scores}) != len(scores):
        raise ValueError("Route ids must be unique.")
    for score in scores:
        if Criterion.TRAVEL_TIME not in score.values:
            raise ValueError(f"Route {score.route_id} has no travel time.")

    weather_aware = all(
        all(spec.criterion in score.values for spec in WEATHER_AWARE_CRITERIA) for score in scores
    )
    criteria = WEATHER_AWARE_CRITERIA if weather_aware else TIME_ONLY_CRITERIA

    def sort_key(score: RouteScore) -> tuple[tuple[int, ...], str]:
        return (
            tuple(spec.quantize(score.values[spec.criterion]) for spec in criteria),
            score.route_id,
        )

    ranked = sorted(scores, key=sort_key)
    best = ranked[0]
    rival = _rival(best, ranked)
    decisive = _decisive_criterion(best, rival, criteria)
    return Recommendation(
        route_id=best.route_id,
        ranking=tuple(score.route_id for score in ranked),
        criteria=criteria,
        compared_with=rival.route_id if rival else None,
        decisive=decisive,
        rationale=_rationale(best, rival, decisive, weather_aware=weather_aware),
        scores=tuple(ranked),
    )


def _rival(best: RouteScore, ranked: Sequence[RouteScore]) -> RouteScore | None:
    """The route to explain the choice against.

    When a faster route exists, the question a driver asks is "why not the
    fastest?", so the rival is the fastest route. Otherwise it is the runner-up.
    """
    best_time = TRAVEL_TIME.quantize(best.values[Criterion.TRAVEL_TIME])
    faster = [
        score
        for score in ranked[1:]
        if TRAVEL_TIME.quantize(score.values[Criterion.TRAVEL_TIME]) < best_time
    ]
    if faster:
        return min(
            faster,
            key=lambda score: (
                TRAVEL_TIME.quantize(score.values[Criterion.TRAVEL_TIME]),
                score.route_id,
            ),
        )
    return ranked[1] if len(ranked) > 1 else None


def _decisive_criterion(
    best: RouteScore, rival: RouteScore | None, criteria: Sequence[CriterionSpec]
) -> Criterion | None:
    if rival is None:
        return None
    for spec in criteria:
        if spec.quantize(best.values[spec.criterion]) < spec.quantize(rival.values[spec.criterion]):
            return spec.criterion
    return None  # tied on every criterion


def _rationale(
    best: RouteScore,
    rival: RouteScore | None,
    decisive: Criterion | None,
    *,
    weather_aware: bool,
) -> str:
    name = f"Route {best.route_id}"
    if rival is None:
        return f"{name} is the only route option found."
    other = f"Route {rival.route_id}"
    if decisive is None:
        return f"{name} and {other} are equivalent on every criterion; {name} is listed first."
    mine, theirs = best.values[decisive], rival.values[decisive]
    if decisive is Criterion.TRAVEL_TIME:
        reason = (
            "Weather data is unavailable, so the fastest route is recommended"
            if not weather_aware
            else "Weather risk is equivalent, so the faster route wins"
        )
        return (
            f"{reason}: {name} ({format_duration(mine)} vs {format_duration(theirs)} on {other})."
        )

    if decisive is Criterion.AVERAGE_RISK:
        values = f"{mine:.2f} vs {theirs:.2f}"
    else:
        mine_mi, theirs_mi = format_mile_pair(mine, theirs)
        values = f"{mine_mi} mi vs {theirs_mi} mi"
    phrase = _COMPARATIVE_PHRASES[decisive]
    extra_s = best.values[Criterion.TRAVEL_TIME] - rival.values[Criterion.TRAVEL_TIME]
    if TRAVEL_TIME.quantize(extra_s) > 0:
        return (
            f"{name} has {phrase} than the faster {other} ({values}), "
            f"for {format_duration(extra_s)} more travel time."
        )
    if TRAVEL_TIME.quantize(extra_s) < 0:
        return f"{name} has {phrase} than {other} ({values}) and is also faster."
    return f"{name} has {phrase} than {other} ({values}) for the same travel time."


def format_mile_pair(first: float, second: float) -> tuple[str, str]:
    """Format two mileages for comparison: whole miles unless they are within a mile.

    Rounding 12.4 vs 12.6 to "12 vs 13" would overstate a 0.2-mile gap, so
    close values keep one decimal.
    """
    decimals = 0 if abs(first - second) >= 1.0 else 1
    return f"{first:.{decimals}f}", f"{second:.{decimals}f}"


def format_duration(seconds: float) -> str:
    """Compact duration such as ``"14h 05m"`` (minutes rounded half up)."""
    total_minutes = math.floor(seconds / 60.0 + 0.5)
    hours, minutes = divmod(total_minutes, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"

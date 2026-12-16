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
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum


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
    decisive: Criterion | None
    runner_up: str | None
    rationale: str

    @property
    def weather_aware(self) -> bool:
        return self.criteria == WEATHER_AWARE_CRITERIA


def recommend(scores: Sequence[RouteScore]) -> Recommendation:
    """Rank routes and explain why the winner beat the runner-up."""
    if not scores:
        raise ValueError("At least one route is required.")
    if len({score.route_id for score in scores}) != len(scores):
        raise ValueError("Route ids must be unique.")

    weather_aware = all(
        all(spec.criterion in score.values for spec in WEATHER_AWARE_CRITERIA) for score in scores
    )
    criteria = WEATHER_AWARE_CRITERIA if weather_aware else TIME_ONLY_CRITERIA
    for score in scores:
        if Criterion.TRAVEL_TIME not in score.values:
            raise ValueError(f"Route {score.route_id} has no travel time.")

    def sort_key(score: RouteScore) -> tuple[tuple[int, ...], str]:
        return (
            tuple(spec.quantize(score.values[spec.criterion]) for spec in criteria),
            score.route_id,
        )

    ranked = sorted(scores, key=sort_key)
    best = ranked[0]
    runner_up = ranked[1] if len(ranked) > 1 else None
    decisive = _decisive_criterion(best, runner_up, criteria)
    return Recommendation(
        route_id=best.route_id,
        ranking=tuple(score.route_id for score in ranked),
        criteria=criteria,
        decisive=decisive,
        runner_up=runner_up.route_id if runner_up else None,
        rationale=_rationale(best, runner_up, decisive, weather_aware=weather_aware),
    )


def _decisive_criterion(
    best: RouteScore, runner_up: RouteScore | None, criteria: Sequence[CriterionSpec]
) -> Criterion | None:
    if runner_up is None:
        return None
    for spec in criteria:
        if spec.quantize(best.values[spec.criterion]) < spec.quantize(
            runner_up.values[spec.criterion]
        ):
            return spec.criterion
    return None  # tied on every criterion


def _rationale(
    best: RouteScore,
    runner_up: RouteScore | None,
    decisive: Criterion | None,
    *,
    weather_aware: bool,
) -> str:
    name = f"Route {best.route_id}"
    if runner_up is None:
        return f"{name} is the only route option found."
    other = f"Route {runner_up.route_id}"
    if decisive is None:
        return f"{name} and {other} are equivalent on every criterion; {name} is listed first."
    mine, theirs = best.values[decisive], runner_up.values[decisive]
    if not weather_aware:
        return (
            f"Weather data is unavailable, so {name} is recommended as the fastest option "
            f"({format_duration(mine)} vs {format_duration(theirs)} on {other})."
        )
    return _explain_win(decisive, name, other, mine, theirs)


def _explain_win(decisive: Criterion, name: str, other: str, mine: float, theirs: float) -> str:
    """One sentence on why ``name`` beat ``other`` on the ``decisive`` criterion."""
    if decisive is Criterion.TRAVEL_TIME:
        return (
            f"Weather risk is equivalent, so the faster route wins: {name} "
            f"({format_duration(mine)} vs {format_duration(theirs)} on {other})."
        )
    if decisive is Criterion.AVERAGE_RISK:
        return (
            f"Severe and High exposure is equal, and {name} has the lower average risk "
            f"({mine:.2f} vs {theirs:.2f} on {other})."
        )
    mine_mi, theirs_mi = format_mile_pair(mine, theirs)
    if decisive is Criterion.NO_TRAVEL_MILES and mine == 0.0:
        return (
            f"{name} avoids No-Travel conditions entirely ({other} crosses {theirs_mi} mi of them)."
        )
    if decisive is Criterion.NO_TRAVEL_MILES:
        return (
            f"Every route crosses No-Travel conditions; {name} has the fewest "
            f"({mine_mi} mi vs {theirs_mi} mi on {other})."
        )
    level = "Severe" if decisive is Criterion.SEVERE_MILES else "High"
    return f"{name} has the fewest {level}-risk miles ({mine_mi} mi vs {theirs_mi} mi on {other})."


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

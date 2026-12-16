"""Recommendation: strict lexicographic priorities, quantization, explanations."""

from __future__ import annotations

import pytest

from planner.domain.recommendation import (
    TIME_ONLY_CRITERIA,
    WEATHER_AWARE_CRITERIA,
    Criterion,
    RouteScore,
    format_duration,
    format_mile_pair,
    recommend,
)

HOUR = 3600.0


def score(
    route_id: str,
    *,
    no_travel: float = 0.0,
    severe: float = 0.0,
    high: float = 0.0,
    average: float = 0.0,
    hours: float = 10.0,
) -> RouteScore:
    return RouteScore(
        route_id,
        {
            Criterion.NO_TRAVEL_MILES: no_travel,
            Criterion.SEVERE_MILES: severe,
            Criterion.HIGH_MILES: high,
            Criterion.AVERAGE_RISK: average,
            Criterion.TRAVEL_TIME: hours * HOUR,
        },
    )


@pytest.mark.parametrize(
    ("better", "worse", "decisive"),
    [
        # Each case: the worse route wins on every *later* criterion, proving
        # that the earlier criterion strictly dominates.
        (
            score("A", no_travel=0, severe=200, high=300, average=3.0, hours=30),
            score("B", no_travel=5, severe=0, high=0, average=0.1, hours=5),
            Criterion.NO_TRAVEL_MILES,
        ),
        (
            score("A", severe=10, high=300, average=2.5, hours=30),
            score("B", severe=25, high=0, average=0.5, hours=5),
            Criterion.SEVERE_MILES,
        ),
        (
            score("A", severe=10, high=40, average=1.9, hours=30),
            score("B", severe=10, high=65, average=0.4, hours=5),
            Criterion.HIGH_MILES,
        ),
        (
            score("A", severe=10, high=40, average=0.30, hours=30),
            score("B", severe=10, high=40, average=0.55, hours=5),
            Criterion.AVERAGE_RISK,
        ),
        (
            score("A", severe=10, high=40, average=0.30, hours=9.5),
            score("B", severe=10, high=40, average=0.30, hours=10.0),
            Criterion.TRAVEL_TIME,
        ),
    ],
)
def test_each_priority_dominates_all_later_ones(
    better: RouteScore, worse: RouteScore, decisive: Criterion
) -> None:
    for order in ([better, worse], [worse, better]):
        result = recommend(order)
        assert result.route_id == better.route_id
        assert result.decisive is decisive
        assert result.ranking == (better.route_id, worse.route_id)


def test_floating_point_noise_never_decides() -> None:
    # 10.04 vs 10.0 severe miles quantize equal, so High miles decide.
    result = recommend([score("A", severe=10.04, high=5), score("B", severe=10.0, high=8)])

    assert result.route_id == "A"
    assert result.decisive is Criterion.HIGH_MILES


def test_full_tie_is_broken_by_route_id_deterministically() -> None:
    result = recommend([score("B"), score("A"), score("C")])

    assert result.ranking == ("A", "B", "C")
    assert result.decisive is None
    assert "equivalent on every criterion" in result.rationale


def test_ranking_orders_all_routes() -> None:
    result = recommend([score("A", severe=30), score("B", severe=0, high=20), score("C", severe=0)])
    assert result.ranking == ("C", "B", "A")
    assert result.compared_with == "B"  # nothing is faster than C, so: the runner-up


def test_a_slower_winner_is_explained_against_the_fastest_route() -> None:
    # A is fastest but stormy; B and C are safe. Drivers ask "why not A?".
    result = recommend(
        [
            score("A", severe=40, hours=10.0),
            score("B", severe=0, hours=10.2),
            score("C", severe=0, hours=10.5),
        ]
    )

    assert result.route_id == "B"
    assert result.compared_with == "A"
    assert result.decisive is Criterion.SEVERE_MILES
    assert result.rationale == (
        "Route B has fewer Severe-risk miles than the faster Route A (0 mi vs 40 mi), "
        "for 12m more travel time."
    )


def test_without_weather_ranks_by_time_only() -> None:
    a = RouteScore("A", {Criterion.TRAVEL_TIME: 12 * HOUR})
    b = RouteScore("B", {Criterion.TRAVEL_TIME: 11 * HOUR})
    result = recommend([a, b])

    assert result.route_id == "B"
    assert result.criteria == TIME_ONLY_CRITERIA
    assert not result.weather_aware
    assert result.rationale == (
        "Weather data is unavailable, so the fastest route is recommended: "
        "Route B (11h 00m vs 12h 00m on Route A)."
    )


def test_single_route() -> None:
    result = recommend([score("A")])

    assert result.route_id == "A"
    assert result.compared_with is None
    assert result.criteria == WEATHER_AWARE_CRITERIA
    assert result.rationale == "Route A is the only route option found."


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        (
            [score("A", hours=9), score("B", no_travel=12, hours=8)],
            "Route A has fewer No-Travel miles than the faster Route B (0 mi vs 12 mi), "
            "for 1h 00m more travel time.",
        ),
        (
            [score("A", severe=0, hours=9), score("C", severe=18.2, hours=10)],
            "Route A has fewer Severe-risk miles than Route C (0 mi vs 18 mi) and is also faster.",
        ),
        (
            [score("A", high=12.4), score("B", high=12.6)],
            "Route A has fewer High-risk miles than Route B (12.4 mi vs 12.6 mi) "
            "for the same travel time.",
        ),
        (
            [score("A", average=0.21), score("B", average=0.35)],
            "Route A has a lower average risk than Route B (0.21 vs 0.35) "
            "for the same travel time.",
        ),
        (
            [score("A", hours=14.0833), score("B", hours=14.6667)],
            "Weather risk is equivalent, so the faster route wins: "
            "Route A (14h 05m vs 14h 40m on Route B).",
        ),
    ],
)
def test_rationale_names_the_decisive_criterion(scores: list[RouteScore], expected: str) -> None:
    assert recommend(scores).rationale == expected


def test_input_validation() -> None:
    with pytest.raises(ValueError, match="At least one"):
        recommend([])
    with pytest.raises(ValueError, match="unique"):
        recommend([score("A"), score("A")])


@pytest.mark.parametrize(
    ("seconds", "expected"), [(0, "0m"), (59 * 60, "59m"), (3600, "1h 00m"), (50_430, "14h 01m")]
)
def test_format_duration(seconds: float, expected: str) -> None:
    assert format_duration(seconds) == expected


def test_format_mile_pair_adds_precision_only_when_values_are_close() -> None:
    assert format_mile_pair(0.0, 18.2) == ("0", "18")
    assert format_mile_pair(40.4, 41.6) == ("40", "42")
    assert format_mile_pair(12.4, 12.6) == ("12.4", "12.6")

"""Road-name normalization and distinguishing route labels."""

from __future__ import annotations

import pytest

from planner.domain.road_names import is_numbered_route, normalize_road_name, route_labels


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("I 80", "I-80"),
        ("I 80 West", "I-80"),
        ("I 80 Expr", "I-80"),
        ("I-25 North", "I-25"),
        ("US 36", "US-36"),
        ("TX 71 Business", "TX-71"),
        ("TX 71 Toll", "TX-71"),
        ("US 101; US 99 Hist", "US-101"),
        ("  Eisenhower   Expressway ", "Eisenhower Expressway"),
        ("Martin Luther King Jr Freeway", "Martin Luther King Jr Freeway"),
    ],
)
def test_normalize_road_name(raw: str, expected: str) -> None:
    assert normalize_road_name(raw) == expected


def test_numbered_route_detection() -> None:
    assert is_numbered_route("I-80")
    assert is_numbered_route("US 36 East")
    assert not is_numbered_route("Main Street")


def test_labels_pick_each_routes_distinguishing_highway() -> None:
    # Metres per road from a real Chicago → Denver truck-routing response.
    usage = [
        {"I-80": 1_019_000, "I-76": 293_000, "I-88": 219_000},
        {"US-36": 561_000, "I-70": 684_000, "I-55": 321_000, "I-72": 149_000},
        {"US-30": 816_000, "I-76": 293_000, "I-80": 271_000, "I-88": 154_000},
    ]
    assert route_labels(usage) == ["via I-80", "via I-70", "via US-30"]


def test_numbered_highways_beat_longer_street_names() -> None:
    usage = [{"Lincoln Road": 50_000, "I-80": 40_000}, {"I-90": 90_000}]
    assert route_labels(usage)[0] == "via I-80"


def test_unique_roads_beat_a_shared_highway() -> None:
    usage = [{"I-80": 500_000, "US-30": 80_000}, {"I-80": 500_000, "US-20": 60_000}]
    assert route_labels(usage) == ["via US-30", "via US-20"]


def test_duplicate_label_is_disambiguated_with_a_second_road() -> None:
    # Route B only uses I-80, which route A also prefers: A gains its runner-up road.
    usage = [{"I-80": 600_000, "US-30": 50_000}, {"I-80": 500_000}, {"I-70": 500_000}]
    assert route_labels(usage) == ["via I-80 & US-30", "via I-80", "via I-70"]


def test_route_without_named_roads() -> None:
    assert route_labels([{}]) == ["Direct route"]

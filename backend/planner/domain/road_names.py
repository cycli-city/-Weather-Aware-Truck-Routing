"""Road-name normalization and distinguishing route labels ("via I-80")."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

# "I 80", "I-80 West", "US 36", "TX 71 Business", "I 80 Expr" ...
_NUMBERED_ROUTE = re.compile(
    r"^(?P<network>I|US|SR|[A-Z]{2})[\s-]+(?P<number>\d{1,4}[A-Z]?)"
    r"(?:\s+(?:North|South|East|West|N|S|E|W|Business|Bus|Express|Expr|Alt|Alternate"
    r"|Bypass|Spur|Loop|Truck|Toll|TEXpress))*$"
)
_NUMBERED_ROUTE_WEIGHT = 1.0
_STREET_NAME_WEIGHT = 0.5


def normalize_road_name(raw: str) -> str:
    """Canonical display form: ``"I 80 West" -> "I-80"``, ``"US 36" -> "US-36"``.

    OSRM ``ref`` values may list several shields ("US 101; US 99 Hist"); the
    first one is used. Other names are only whitespace-normalized.
    """
    first = raw.split(";", 1)[0]
    cleaned = " ".join(first.split())
    match = _NUMBERED_ROUTE.match(cleaned)
    if match:
        return f"{match['network']}-{match['number']}"
    return cleaned


def is_numbered_route(name: str) -> bool:
    """True for highway shields, raw ("I 80 West") or normalized ("I-80")."""
    return _NUMBERED_ROUTE.match(name) is not None


def route_labels(road_usage: Sequence[Mapping[str, float]]) -> list[str]:
    """Choose a short label that tells each route apart from the others.

    ``road_usage[i]`` maps a normalized road name to the metres route ``i``
    drives on it. A road *distinguishes* route ``i`` by how much more of route
    ``i`` it carries than of any other route; numbered highways are preferred to
    street names. Routes that would still share a label get a second road.
    """
    primary = [
        _best_road(index, road_usage, exclude=frozenset()) for index in range(len(road_usage))
    ]
    labels = []
    for index, road in enumerate(primary):
        if road is None:
            labels.append("Direct route")
            continue
        label = f"via {road}"
        if primary.count(road) > 1:
            secondary = _best_road(index, road_usage, exclude=frozenset({road}))
            if secondary is not None:
                label = f"via {road} & {secondary}"
        labels.append(label)
    return labels


def _best_road(
    index: int, road_usage: Sequence[Mapping[str, float]], *, exclude: frozenset[str]
) -> str | None:
    usage = road_usage[index]
    others = [other for position, other in enumerate(road_usage) if position != index]

    def score(name: str) -> tuple[float, float]:
        advantage = usage[name] - max((other.get(name, 0.0) for other in others), default=0.0)
        weight = _NUMBERED_ROUTE_WEIGHT if is_numbered_route(name) else _STREET_NAME_WEIGHT
        return (advantage * weight, usage[name] * weight)

    candidates = [name for name in usage if name and name not in exclude]
    if not candidates:
        return None
    return max(candidates, key=score)

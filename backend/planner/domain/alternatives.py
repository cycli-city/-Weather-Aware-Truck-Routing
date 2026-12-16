"""Choosing route alternatives that are reasonable and genuinely different.

Routing engines return at most two alternates and often fewer. To still offer
three options, the planner asks for detours through *via points* placed to
either side of the main route. Every candidate, native or detour, must pass the
same filters before it is offered:

* **Reasonable**: at most 50% slower than the fastest route, and free of
  out-and-back spurs (a symptom of a badly placed via point).
* **Distinct**: less than 90% of its length shared with any route already
  selected; otherwise it is the same route with a cosmetic difference.

Candidates are considered fastest first, so the selection is deterministic.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from planner.domain.geo import (
    LatLon,
    backtracking_fraction,
    destination_point,
    haversine_m,
    initial_bearing_deg,
    overlap_fraction,
)
from planner.domain.route import DrivingRoute

MAX_SLOWDOWN_RATIO: Final = 1.5
MAX_SHARED_FRACTION: Final = 0.9
MAX_BACKTRACK_FRACTION: Final = 0.03
OVERLAP_TOLERANCE_M: Final = 200.0

# Via points: offset perpendicular to the route by a share of the trip's
# straight-line length (bounded), at the midpoint first, then the thirds.
_DETOUR_OFFSET_SHARE: Final = 0.18
_MIN_DETOUR_OFFSET_M: Final = 15_000.0
_MAX_DETOUR_OFFSET_M: Final = 160_000.0
_DETOUR_ANCHORS: Final = ((0.5, 1.0), (0.35, 0.8), (0.65, 0.8))  # (fraction, offset scale)
_HEADING_BASELINE_M: Final = 5_000.0
_OFFSET_STEPS: Final = 20


def select_distinct_routes(
    candidates: Sequence[DrivingRoute],
    *,
    limit: int,
    selected: Sequence[DrivingRoute] = (),
) -> list[DrivingRoute]:
    """Extend ``selected`` with the fastest acceptable candidates, up to ``limit`` routes."""
    kept = list(selected)
    pool = sorted(candidates, key=lambda route: route.drive_s)
    if not kept and not pool:
        return kept
    fastest_s = min(route.drive_s for route in [*kept, *pool])
    for candidate in pool:
        if len(kept) >= limit:
            break
        if is_acceptable_alternative(candidate, kept, fastest_s=fastest_s):
            kept.append(candidate)
    return kept


def is_acceptable_alternative(
    candidate: DrivingRoute, selected: Sequence[DrivingRoute], *, fastest_s: float
) -> bool:
    if candidate.drive_s > MAX_SLOWDOWN_RATIO * fastest_s:
        return False
    if any(
        overlap_fraction(candidate.path, other.path, tolerance_m=OVERLAP_TOLERANCE_M)
        >= MAX_SHARED_FRACTION
        for other in selected
    ):
        return False
    return backtracking_fraction(candidate.path) <= MAX_BACKTRACK_FRACTION


def detour_via_points(
    main: DrivingRoute,
    *,
    max_total_crow_m: float | None = None,
) -> list[LatLon]:
    """Via points to either side of ``main``, most promising first.

    ``max_total_crow_m`` caps the origin→via→destination straight-line length
    for engines with a distance limit: offsets shrink until the via point fits,
    and sides that cannot fit are skipped.
    """
    origin, destination = main.path.start, main.path.end
    crow_m = haversine_m(origin, destination)
    base_offset_m = min(
        max(_DETOUR_OFFSET_SHARE * crow_m, _MIN_DETOUR_OFFSET_M), _MAX_DETOUR_OFFSET_M
    )

    points: list[LatLon] = []
    for fraction, scale in _DETOUR_ANCHORS:
        along_m = fraction * main.distance_m
        anchor = main.path.position_at(along_m)
        heading = initial_bearing_deg(
            main.path.position_at(along_m - _HEADING_BASELINE_M),
            main.path.position_at(along_m + _HEADING_BASELINE_M),
        )
        for side in (90.0, -90.0):
            bearing = heading + side
            offset_m = base_offset_m * scale
            if max_total_crow_m is not None:
                offset_m = _largest_fitting_offset_m(
                    origin,
                    destination,
                    anchor=anchor,
                    bearing_deg=bearing,
                    desired_m=offset_m,
                    budget_m=max_total_crow_m,
                )
            if offset_m >= _MIN_DETOUR_OFFSET_M:
                points.append(destination_point(anchor, bearing, offset_m))
    return points


def _largest_fitting_offset_m(
    origin: LatLon,
    destination: LatLon,
    *,
    anchor: LatLon,
    bearing_deg: float,
    desired_m: float,
    budget_m: float,
) -> float:
    """Largest offset (in 5% steps of ``desired_m``) within the crow-length budget, else 0.

    The constraint is evaluated exactly rather than via a planar approximation,
    because real routes rarely lie on the straight line between their ends.
    """
    for step in range(_OFFSET_STEPS, 0, -1):
        offset_m = desired_m * step / _OFFSET_STEPS
        via = destination_point(anchor, bearing_deg, offset_m)
        if haversine_m(origin, via) + haversine_m(via, destination) <= budget_m:
            return offset_m
    return 0.0

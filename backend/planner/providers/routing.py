"""The routing-provider contract shared by all routing engines."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from planner.domain.geo import LatLon
from planner.domain.route import DrivingRoute, RoutingEngine


@dataclass(frozen=True, slots=True)
class TruckProfile:
    """Vehicle dimensions used for truck-restricted routing.

    Defaults describe a typical US tractor with a 53-ft trailer: 13 ft 6 in
    tall, 8 ft 6 in wide, about 71 ft long overall.
    """

    gross_weight_lb: float
    height_m: float = 4.11
    width_m: float = 2.6
    length_m: float = 21.64


class RoutingProvider(Protocol):
    @property
    def engine(self) -> RoutingEngine: ...

    def routes(
        self,
        origin: LatLon,
        destination: LatLon,
        *,
        vehicle: TruckProfile,
        via: LatLon | None = None,
        alternatives: int = 2,
    ) -> list[DrivingRoute]:
        """Return the engine's best route first, then up to ``alternatives`` more.

        Alternatives are only requested when ``via`` is ``None``.
        """
        ...

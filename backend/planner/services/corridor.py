"""Weather heatmap along the trip corridor: 49 hourly frames (departure + 0…48 h).

Each frame holds, for every corridor cell, four one-byte channels:

========= ===== ======================================================
channel   scale meaning
========= ===== ======================================================
risk      1     overall risk level 0–4 for the requested load
wind_mph  0.5   sustained wind, 0–127 mph in 0.5 mph steps
rain_in   0.005 liquid precipitation rate, 0–1.27 in/hr
snow_in   0.02  snowfall rate, 0–5.08 in/hr
========= ===== ======================================================

255 marks a missing value. One byte per value keeps a 200-cell × 49-frame
corridor under 40 kB, and maps directly onto a GPU texture in the browser.
Risk levels come from the same rules as the checkpoints (vectorized).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

import numpy as np
from numpy.typing import NDArray

from planner.domain.corridor import CorridorGrid, build_corridor_grid
from planner.domain.geo import LatLon, Path
from planner.domain.risk import MISSING_LEVEL, SPEC_RULESET, RiskRuleset, risk_levels
from planner.services.forecasts import ForecastService, floor_to_hour

FRAME_HOURS: Final = 48
MISSING_BYTE: Final = 255


@dataclass(frozen=True, slots=True)
class Channel:
    name: str
    unit: str
    scale: float  # physical value = byte value * scale


CHANNELS: Final = (
    Channel("risk_level", "level", 1.0),
    Channel("wind_mph", "mph", 0.5),
    Channel("rain_in_hr", "in/hr", 0.005),
    Channel("snow_in_hr", "in/hr", 0.02),
)


@dataclass(frozen=True, slots=True, eq=False)
class CorridorForecast:
    grid: CorridorGrid
    start: datetime
    frames: NDArray[np.uint8]  # (frame, active cell, channel)
    radius_m: float
    fetched_locations: int

    @property
    def frame_count(self) -> int:
        return int(self.frames.shape[0])


class CorridorForecaster:
    def __init__(
        self,
        forecast_service: ForecastService,
        *,
        radius_m: float,
        max_cells: int,
        ruleset: RiskRuleset = SPEC_RULESET,
    ) -> None:
        self._forecasts = forecast_service
        self._radius_m = radius_m
        self._max_cells = max_cells
        self._ruleset = ruleset

    def forecast(
        self, paths: Sequence[Path], *, start: datetime, load_lb: float, hours: int = FRAME_HOURS
    ) -> CorridorForecast:
        grid = build_corridor_grid(paths, radius_m=self._radius_m, max_cells=self._max_cells)
        lat, lon = grid.centers(grid.active)
        points = [LatLon(round(a, 4), round(b, 4)) for a, b in zip(lat, lon, strict=True)]
        first_hour = floor_to_hour(start)
        result = self._forecasts.hourly(
            points, start=first_hour, end=first_hour + timedelta(hours=hours)
        )

        frame_count = hours + 1
        wind, rain, snow = (np.full((frame_count, len(points)), np.nan) for _ in range(3))
        for index, point in enumerate(points):
            values = result.series[point].hourly_values(first_hour, frame_count)
            if values is not None:
                wind[:, index], rain[:, index] = values.wind_mph, values.rain_in_hr
                snow[:, index] = values.snow_in_hr

        levels = risk_levels(wind, rain, snow, load_lb=load_lb, ruleset=self._ruleset)
        frames = np.stack(
            (
                _encode_levels(levels),
                _encode(wind, CHANNELS[1].scale),
                _encode(rain, CHANNELS[2].scale),
                _encode(snow, CHANNELS[3].scale),
            ),
            axis=-1,
        )
        return CorridorForecast(
            grid=grid,
            start=first_hour,
            frames=frames,
            radius_m=self._radius_m,
            fetched_locations=result.fetched_locations,
        )


def _encode(values: NDArray[np.float64], scale: float) -> NDArray[np.uint8]:
    """Quantize to one byte (0–254); NaN becomes ``MISSING_BYTE``."""
    quantized = np.clip(np.rint(np.nan_to_num(values / scale, nan=0.0)), 0, MISSING_BYTE - 1)
    return np.where(np.isnan(values), MISSING_BYTE, quantized).astype(np.uint8)


def _encode_levels(levels: NDArray[np.int8]) -> NDArray[np.uint8]:
    """Risk levels 0–4 as bytes; ``MISSING_LEVEL`` becomes ``MISSING_BYTE``."""
    encoded = levels.astype(np.uint8)  # -1 would wrap; it is overwritten just below
    encoded[levels == MISSING_LEVEL] = MISSING_BYTE
    return encoded

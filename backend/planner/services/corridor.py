"""Weather heatmap along the trip corridor: 49 hourly frames (departure + 0…48 h).

Each frame holds, for every corridor cell, three one-byte channels:

============ ===== ==================================================
channel      scale meaning
============ ===== ==================================================
wind_mph     0.5   sustained wind, 0–127 mph in 0.5 mph steps
rain_in_hr   0.005 liquid precipitation rate, 0–1.27 in/hr
snow_in_hr   0.02  snowfall rate, 0–5.08 in/hr
============ ===== ==================================================

255 marks a missing value. One byte per value keeps a 250-cell × 49-frame
corridor near 40 kB, and maps directly onto a GPU texture in the browser.

Risk is not sent per cell. Instead each channel carries a lookup table: the
risk level of every byte value on its own, at the requested load. The rules
are separable (load rules depend on wind alone, and a cell's level is the
maximum over hazards), so a cell's level is the maximum of its channels'
lookups. That lets the browser classify the *interpolated* weather at every
pixel, which draws smooth risk contours instead of blocky cells, while the
rules themselves stay on the server.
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
from planner.domain.risk import SPEC_RULESET, Hazard, RiskRuleset, risk_levels
from planner.services.forecasts import ForecastService, floor_to_hour

FRAME_HOURS: Final = 48
MISSING_BYTE: Final = 255


@dataclass(frozen=True, slots=True)
class Channel:
    name: str
    unit: str
    scale: float  # physical value = byte value * scale
    hazard: Hazard

    def risk_lookup(self, *, load_lb: float, ruleset: RiskRuleset) -> tuple[int, ...]:
        """Risk level of each byte value 0–254 of this channel, other hazards calm."""
        values = np.arange(MISSING_BYTE, dtype=np.float64) * self.scale
        calm = np.zeros_like(values)
        by_hazard = {hazard: values if hazard is self.hazard else calm for hazard in Hazard}
        levels = risk_levels(
            by_hazard[Hazard.WIND],
            by_hazard[Hazard.RAIN],
            by_hazard[Hazard.SNOW],
            load_lb=load_lb,
            ruleset=ruleset,
        )
        return tuple(int(level) for level in levels)


CHANNELS: Final = (
    Channel("wind_mph", "mph", 0.5, Hazard.WIND),
    Channel("rain_in_hr", "in/hr", 0.005, Hazard.RAIN),
    Channel("snow_in_hr", "in/hr", 0.02, Hazard.SNOW),
)


@dataclass(frozen=True, slots=True)
class EncodedChannel:
    """A channel of one response, with its risk lookup for the requested load."""

    channel: Channel
    risk_levels: tuple[int, ...]


@dataclass(frozen=True, slots=True, eq=False)
class CorridorForecast:
    grid: CorridorGrid
    start: datetime
    channels: tuple[EncodedChannel, ...]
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
        values = {hazard: np.full((frame_count, len(points)), np.nan) for hazard in Hazard}
        for index, point in enumerate(points):
            series = result.series[point].hourly_values(first_hour, frame_count)
            if series is not None:
                values[Hazard.WIND][:, index] = series.wind_mph
                values[Hazard.RAIN][:, index] = series.rain_in_hr
                values[Hazard.SNOW][:, index] = series.snow_in_hr

        return CorridorForecast(
            grid=grid,
            start=first_hour,
            channels=tuple(
                EncodedChannel(channel, channel.risk_lookup(load_lb=load_lb, ruleset=self._ruleset))
                for channel in CHANNELS
            ),
            frames=np.stack(
                [_encode(values[channel.hazard], channel.scale) for channel in CHANNELS], axis=-1
            ),
            radius_m=self._radius_m,
            fetched_locations=result.fetched_locations,
        )


def _encode(values: NDArray[np.float64], scale: float) -> NDArray[np.uint8]:
    """Quantize to one byte (0–254); NaN becomes ``MISSING_BYTE``."""
    quantized = np.clip(np.rint(np.nan_to_num(values / scale, nan=0.0)), 0, MISSING_BYTE - 1)
    return np.where(np.isnan(values), MISSING_BYTE, quantized).astype(np.uint8)

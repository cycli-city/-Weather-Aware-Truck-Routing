"""Hourly forecast series and how they are sampled at a truck's arrival time.

Hourly forecast variables come in two flavours and sampling respects each:

* **Instantaneous** values (sustained wind, temperature) describe the moment on
  the hour, so the value at an arbitrary instant is linearly interpolated
  between the two bracketing hours.
* **Preceding-hour aggregates** (rain, showers and snowfall totals; the gust
  maximum) describe the hour *ending* at the timestamp. An hourly total is
  exactly the mean rate in in/hr over that hour, so the rate a truck meets at
  13:20 is the 14:00 value, which covers (13:00, 14:00]. These are deliberately
  not interpolated: blending a convective burst into the neighbouring hours
  would understate the peak a driver actually drives through.

Wind risk uses the *sustained* 10 m wind speed, the quantity the risk table is
expressed in; gusts are carried along for display.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import numpy as np
from numpy.typing import ArrayLike, NDArray

from planner.domain.units import SECONDS_PER_HOUR

FloatArray = NDArray[np.float64]

ONE_HOUR = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class WeatherConditions:
    """Weather the truck is expected to meet at one place and time."""

    wind_mph: float
    gust_mph: float | None
    rain_in_hr: float
    snow_in_hr: float
    temperature_f: float | None
    weather_code: int | None


@dataclass(frozen=True, slots=True)
class HourlyValues:
    """Exact on-the-hour values for a run of consecutive hours (NaN = missing)."""

    wind_mph: FloatArray
    rain_in_hr: FloatArray
    snow_in_hr: FloatArray


class HourlyForecast:
    """An hour-aligned forecast series for one location (values NaN where missing)."""

    __slots__ = ("_gust", "_rain", "_snow", "_start", "_temperature", "_weather_code", "_wind")

    def __init__(
        self,
        *,
        start: datetime,
        wind_mph: ArrayLike,
        gust_mph: ArrayLike,
        rain_in: ArrayLike,
        snow_in: ArrayLike,
        temperature_f: ArrayLike,
        weather_code: ArrayLike,
    ) -> None:
        if start.tzinfo is None or start.utcoffset() != timedelta(0):
            raise ValueError("start must be a UTC-aware datetime.")
        if (start.minute, start.second, start.microsecond) != (0, 0, 0):
            raise ValueError("start must be on the hour.")
        series = [
            _readonly_float_array(values)
            for values in (wind_mph, gust_mph, rain_in, snow_in, temperature_f, weather_code)
        ]
        lengths = {array.size for array in series}
        if len(lengths) != 1 or 0 in lengths:
            raise ValueError("All hourly series must be non-empty and of equal length.")
        self._start = start.astimezone(UTC)
        (
            self._wind,
            self._gust,
            self._rain,
            self._snow,
            self._temperature,
            self._weather_code,
        ) = series

    @property
    def start(self) -> datetime:
        return self._start

    @property
    def hours(self) -> int:
        return int(self._wind.size)

    @property
    def end(self) -> datetime:
        """Timestamp of the last hourly value."""
        return self._start + (self.hours - 1) * ONE_HOUR

    def covers(self, at: datetime) -> bool:
        return self._start <= at <= self.end

    def conditions_at(self, at: datetime) -> WeatherConditions | None:
        """Conditions at instant ``at``; ``None`` outside the series or if data is missing."""
        if not self.covers(at):
            return None
        offset_h = (at - self._start).total_seconds() / SECONDS_PER_HOUR
        floor_index = math.floor(offset_h)
        fraction = offset_h - floor_index
        # The hour containing `at` ends at the next timestamp (or at `at` itself).
        period_index = floor_index if fraction == 0.0 else floor_index + 1

        wind = _interpolate(self._wind, floor_index, fraction)
        rain = float(self._rain[period_index])
        snow = float(self._snow[period_index])
        if math.isnan(wind) or math.isnan(rain) or math.isnan(snow):
            return None
        return WeatherConditions(
            wind_mph=wind,
            gust_mph=_optional(float(self._gust[period_index])),
            rain_in_hr=rain,
            snow_in_hr=snow,
            temperature_f=_optional(_interpolate(self._temperature, floor_index, fraction)),
            weather_code=_optional_int(float(self._weather_code[period_index])),
        )

    def hourly_values(self, first: datetime, count: int) -> HourlyValues | None:
        """On-the-hour values for ``count`` hours from ``first`` (None if not covered).

        At an exact hour the interpolation and period rules above coincide with
        the stored value, so this is equivalent to calling ``conditions_at`` for
        each hour, without the per-call overhead.
        """
        if count < 1 or (first.minute, first.second, first.microsecond) != (0, 0, 0):
            raise ValueError("first must be on the hour and count positive.")
        offset_h = (first - self._start).total_seconds() / SECONDS_PER_HOUR
        start_index = round(offset_h)
        if start_index < 0 or start_index + count > self.hours:
            return None
        window = slice(start_index, start_index + count)
        return HourlyValues(
            wind_mph=self._wind[window],
            rain_in_hr=self._rain[window],
            snow_in_hr=self._snow[window],
        )

    def split_by_day(self) -> list[tuple[datetime, HourlyForecast]]:
        """Split into whole UTC days ``(day_start, series)`` for per-day caching."""
        if self._start.hour != 0 or self.hours % 24 != 0:
            raise ValueError("Only whole-day series can be split by day.")
        return [
            (self._start + timedelta(days=day), self._slice(day * 24, 24))
            for day in range(self.hours // 24)
        ]

    @classmethod
    def concatenate(cls, parts: Sequence[HourlyForecast]) -> HourlyForecast:
        """Join contiguous series (each must start right after the previous one ends)."""
        if not parts:
            raise ValueError("Nothing to concatenate.")
        for previous, current in pairwise(parts):
            if current.start != previous.end + ONE_HOUR:
                raise ValueError("Series are not contiguous.")
        return cls(
            start=parts[0].start,
            wind_mph=np.concatenate([part._wind for part in parts]),
            gust_mph=np.concatenate([part._gust for part in parts]),
            rain_in=np.concatenate([part._rain for part in parts]),
            snow_in=np.concatenate([part._snow for part in parts]),
            temperature_f=np.concatenate([part._temperature for part in parts]),
            weather_code=np.concatenate([part._weather_code for part in parts]),
        )

    def _slice(self, offset: int, count: int) -> HourlyForecast:
        window = slice(offset, offset + count)
        return HourlyForecast(
            start=self._start + offset * ONE_HOUR,
            wind_mph=self._wind[window],
            gust_mph=self._gust[window],
            rain_in=self._rain[window],
            snow_in=self._snow[window],
            temperature_f=self._temperature[window],
            weather_code=self._weather_code[window],
        )


def _readonly_float_array(values: ArrayLike) -> FloatArray:
    array = np.array(values, dtype=np.float64).reshape(-1)
    array.flags.writeable = False
    return array


def _interpolate(values: FloatArray, floor_index: int, fraction: float) -> float:
    if fraction == 0.0:
        return float(values[floor_index])
    lower, upper = float(values[floor_index]), float(values[floor_index + 1])
    return lower + (upper - lower) * fraction


def _optional(value: float) -> float | None:
    return None if math.isnan(value) else value


def _optional_int(value: float) -> int | None:
    return None if math.isnan(value) else int(value)

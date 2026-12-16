"""The trip-corridor grid on which the weather heatmap is sampled.

Cells are square in Web Mercator, the projection of the map. The x axis is
longitude and the y axis is the Mercator ordinate expressed in degree units, so
a cell spans ``resolution_deg`` on both axes. A texture whose texels are these
cells drapes onto the map without distortion, which lets the browser
interpolate the field bilinearly on the GPU.

Cells belong to a *global* lattice (cell ``i`` spans ``[i·s, (i+1)·s)``), so
nearby or repeated trips produce identical cell centres and reuse cached
forecasts. The resolution adapts to the corridor's size so that the number of
cells (each one a weather-API call) stays within a budget.

Alternative routes often run a few cells apart. A morphological closing fills
the narrow strips between their corridors, which would otherwise be unsampled
holes in the middle of the heatmap; wider separations stay separate.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
from numpy.typing import NDArray

from planner.domain.geo import EARTH_RADIUS_M, Path

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]

MERCATOR_MAX_LAT: Final = 85.05112878
RESOLUTION_LADDER_DEG: Final = (
    0.05, 0.075, 0.1, 0.125, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.75, 1.0, 1.25, 1.5, 2.0,
)  # fmt: skip
_SAMPLE_STEP_M: Final = 2_000.0
_SAMPLE_CHUNK: Final = 256


def mercator_y(lat_deg: FloatArray | float) -> FloatArray:
    """Web-Mercator ordinate in degree units (equals latitude near the equator)."""
    phi = np.radians(np.clip(lat_deg, -MERCATOR_MAX_LAT, MERCATOR_MAX_LAT))
    result: FloatArray = np.degrees(np.log(np.tan(np.pi / 4.0 + phi / 2.0)))
    return result


def latitude_from_mercator_y(y_deg: FloatArray | float) -> FloatArray:
    result: FloatArray = np.degrees(2.0 * np.arctan(np.exp(np.radians(y_deg))) - np.pi / 2.0)
    return result


@dataclass(frozen=True, slots=True, eq=False)
class CorridorGrid:
    """A rectangular window of the global lattice plus the cells inside the corridor.

    Rows run north to south and columns west to east; ``active`` holds the
    row-major flat indices (``row * columns + column``) of corridor cells. The
    window carries a one-cell margin so edge cells can fade out smoothly.
    """

    resolution_deg: float
    first_column: int  # global lattice x-index of the west-most column
    top_row: int  # global lattice y-index of the north-most row
    columns: int
    rows: int
    active: IntArray

    @property
    def west(self) -> float:
        return self.first_column * self.resolution_deg

    @property
    def east(self) -> float:
        return (self.first_column + self.columns) * self.resolution_deg

    @property
    def north(self) -> float:
        return float(latitude_from_mercator_y((self.top_row + 1) * self.resolution_deg))

    @property
    def south(self) -> float:
        return float(latitude_from_mercator_y((self.top_row - self.rows + 1) * self.resolution_deg))

    def centers(self, flat_indices: IntArray) -> tuple[FloatArray, FloatArray]:
        """Latitude/longitude of the centres of the given cells."""
        rows, columns = np.divmod(flat_indices, self.columns)
        lon = (self.first_column + columns + 0.5) * self.resolution_deg
        lat = latitude_from_mercator_y((self.top_row - rows + 0.5) * self.resolution_deg)
        return lat, lon


def build_corridor_grid(paths: Sequence[Path], *, radius_m: float, max_cells: int) -> CorridorGrid:
    """Cover every point within ``radius_m`` of any path using at most ``max_cells`` cells.

    Picks the finest resolution on :data:`RESOLUTION_LADDER_DEG` that fits the
    budget, starting from an area-based estimate so usually only one or two
    candidate resolutions are evaluated. Gaps of up to two cells between
    corridor strands are filled (see :func:`close_narrow_gaps`), so every active
    cell lies within ``radius_m`` of a path or next to a cell that does.
    """
    if not paths:
        raise ValueError("At least one path is required.")
    if radius_m <= 0.0 or max_cells < 1:
        raise ValueError("radius_m and max_cells must be positive.")

    samples = [path.resampled(_SAMPLE_STEP_M) for path in paths]
    lat = np.concatenate([sample.lat for sample in samples])
    lon = np.concatenate([sample.lon for sample in samples])

    for resolution in _candidate_resolutions(paths, lat, radius_m, max_cells):
        cells = close_narrow_gaps(_corridor_cells(lat, lon, radius_m, resolution))
        if len(cells) <= max_cells or resolution == RESOLUTION_LADDER_DEG[-1]:
            return _grid_from_cells(cells, resolution)
    raise AssertionError("unreachable: the coarsest resolution always returns")


def _candidate_resolutions(
    paths: Sequence[Path], lat: FloatArray, radius_m: float, max_cells: int
) -> list[float]:
    """Ladder resolutions from just below the area-based estimate up to the coarsest."""
    corridor_area_m2 = sum(path.length_m * 2.0 * radius_m for path in paths) + math.pi * radius_m**2
    meters_per_degree = math.radians(1.0) * EARTH_RADIUS_M * math.cos(math.radians(np.mean(lat)))
    estimate_deg = math.sqrt(corridor_area_m2 / max_cells) / meters_per_degree
    # Alternatives overlap, so summing their corridors overestimates the area and
    # thus the resolution needed: start two rungs finer than the estimate.
    start = max(0, int(np.searchsorted(RESOLUTION_LADDER_DEG, estimate_deg)) - 2)
    return list(RESOLUTION_LADDER_DEG[start:])


def _corridor_cells(
    lat: FloatArray, lon: FloatArray, radius_m: float, resolution: float
) -> set[tuple[int, int]]:
    """Lattice cells whose centre lies within ``radius_m`` of any sample point."""
    x = lon / resolution
    y = mercator_y(lat) / resolution
    # Mercator is conformal: around a point, one lattice unit spans this many metres.
    cell_m = math.radians(resolution) * EARTH_RADIUS_M * np.cos(np.radians(lat))
    reach = math.ceil(radius_m / float(cell_m.min())) + 1
    offsets = np.arange(-reach, reach + 1)
    dx, dy = (grid.ravel() for grid in np.meshgrid(offsets, offsets))

    cells: set[tuple[int, int]] = set()
    for start in range(0, x.size, _SAMPLE_CHUNK):
        chunk = slice(start, start + _SAMPLE_CHUNK)
        column = np.floor(x[chunk])[:, None] + dx[None, :]
        row = np.floor(y[chunk])[:, None] + dy[None, :]
        distance_m = (
            np.hypot(column + 0.5 - x[chunk, None], row + 0.5 - y[chunk, None])
            * cell_m[chunk, None]
        )
        inside = distance_m <= radius_m
        cells.update(
            zip(column[inside].astype(int).tolist(), row[inside].astype(int).tolist(), strict=True)
        )
    return cells


def close_narrow_gaps(cells: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """Morphological closing with a 3×3 square: fills gaps up to two cells wide.

    Closing (dilate, then erode) only ever adds cells, and only cells enclosed
    by the set within one cell on every side, such as the strip between two
    nearly parallel routes or a notch in a corridor's edge.
    """
    if not cells:
        return set()
    columns = np.fromiter((cell[0] for cell in cells), dtype=np.int64, count=len(cells))
    rows = np.fromiter((cell[1] for cell in cells), dtype=np.int64, count=len(cells))
    # A two-cell margin keeps the dilated set off the window border, so the
    # erosion's out-of-window padding never removes a cell it should keep.
    x0, y0 = int(columns.min()) - 2, int(rows.min()) - 2
    occupied = np.zeros((int(rows.max()) - y0 + 3, int(columns.max()) - x0 + 3), dtype=bool)
    occupied[rows - y0, columns - x0] = True

    closed = _erode(_dilate(occupied))
    filled_rows, filled_columns = np.nonzero(closed)
    return set(zip((filled_columns + x0).tolist(), (filled_rows + y0).tolist(), strict=True))


def _neighbourhood_views(mask: NDArray[np.bool_], *, pad_value: bool) -> list[NDArray[np.bool_]]:
    """The mask shifted to each of the nine offsets of a 3×3 neighbourhood."""
    height, width = mask.shape
    padded = np.pad(mask, 1, constant_values=pad_value)
    return [padded[dy : dy + height, dx : dx + width] for dy in range(3) for dx in range(3)]


def _dilate(mask: NDArray[np.bool_]) -> NDArray[np.bool_]:
    result: NDArray[np.bool_] = np.logical_or.reduce(_neighbourhood_views(mask, pad_value=False))
    return result


def _erode(mask: NDArray[np.bool_]) -> NDArray[np.bool_]:
    result: NDArray[np.bool_] = np.logical_and.reduce(_neighbourhood_views(mask, pad_value=False))
    return result


def _grid_from_cells(cells: set[tuple[int, int]], resolution: float) -> CorridorGrid:
    columns_idx = np.fromiter((cell[0] for cell in cells), dtype=np.int64, count=len(cells))
    rows_idx = np.fromiter((cell[1] for cell in cells), dtype=np.int64, count=len(cells))
    first_column = int(columns_idx.min()) - 1
    top_row = int(rows_idx.max()) + 1
    columns = int(columns_idx.max()) + 1 - first_column + 1
    rows = top_row - (int(rows_idx.min()) - 1) + 1
    flat = (top_row - rows_idx) * columns + (columns_idx - first_column)
    return CorridorGrid(
        resolution_deg=resolution,
        first_column=first_column,
        top_row=top_row,
        columns=columns,
        rows=rows,
        active=np.sort(flat).astype(np.int64),
    )

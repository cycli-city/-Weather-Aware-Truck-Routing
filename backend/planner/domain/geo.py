"""Spherical-earth geometry for route polylines.

Haversine on a sphere of mean Earth radius is within ~0.5% of the WGS-84
ellipsoid: far inside the uncertainty of any weather forecast, and simple to
vectorize with numpy, which matters for 10k+ vertex long-haul routes.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
from numpy.typing import ArrayLike, NDArray

EARTH_RADIUS_M: Final = 6_371_008.8

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]


@dataclass(frozen=True, slots=True)
class LatLon:
    """A WGS-84 coordinate in decimal degrees."""

    lat: float
    lon: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.lat) and -90.0 <= self.lat <= 90.0):
            raise ValueError(f"Latitude out of range: {self.lat}")
        if not (math.isfinite(self.lon) and -180.0 <= self.lon <= 180.0):
            raise ValueError(f"Longitude out of range: {self.lon}")

    def rounded(self, decimals: int) -> LatLon:
        return LatLon(round(self.lat, decimals), round(self.lon, decimals))


def haversine_m(a: LatLon, b: LatLon) -> float:
    """Great-circle distance between two coordinates, in metres."""
    return float(haversine_m_array(a.lat, a.lon, b.lat, b.lon))


def haversine_m_array(
    lat1: ArrayLike, lon1: ArrayLike, lat2: ArrayLike, lon2: ArrayLike
) -> FloatArray:
    """Vectorized great-circle distance in metres (inputs in degrees, broadcastable)."""
    phi1 = np.radians(lat1)
    phi2 = np.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = np.radians(np.asarray(lon2, dtype=np.float64) - np.asarray(lon1, dtype=np.float64))
    h = np.sin(d_phi / 2.0) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(d_lambda / 2.0) ** 2
    result: FloatArray = 2.0 * EARTH_RADIUS_M * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))
    return result


def initial_bearing_deg(a: LatLon, b: LatLon) -> float:
    """Initial great-circle bearing from ``a`` to ``b`` in degrees, ``[0, 360)``."""
    phi1, phi2 = math.radians(a.lat), math.radians(b.lat)
    d_lambda = math.radians(b.lon - a.lon)
    y = math.sin(d_lambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lambda)
    return math.degrees(math.atan2(y, x)) % 360.0


def destination_point(origin: LatLon, bearing_deg: float, distance_m: float) -> LatLon:
    """Point reached travelling ``distance_m`` along a great circle from ``origin``."""
    angular = distance_m / EARTH_RADIUS_M
    bearing = math.radians(bearing_deg)
    phi1, lambda1 = math.radians(origin.lat), math.radians(origin.lon)
    phi2 = math.asin(
        math.sin(phi1) * math.cos(angular) + math.cos(phi1) * math.sin(angular) * math.cos(bearing)
    )
    lambda2 = lambda1 + math.atan2(
        math.sin(bearing) * math.sin(angular) * math.cos(phi1),
        math.cos(angular) - math.sin(phi1) * math.sin(phi2),
    )
    lon = (math.degrees(lambda2) + 540.0) % 360.0 - 180.0
    return LatLon(math.degrees(phi2), lon)


class Path:
    """An immutable polyline with the cumulative along-path distance of each vertex."""

    __slots__ = ("_cum_m", "_lat", "_lon")

    def __init__(self, lat: ArrayLike, lon: ArrayLike, cum_m: ArrayLike | None = None) -> None:
        lat_arr = np.array(lat, dtype=np.float64)
        lon_arr = np.array(lon, dtype=np.float64)
        if lat_arr.ndim != 1 or lat_arr.shape != lon_arr.shape:
            raise ValueError("lat and lon must be 1-D arrays of equal length.")
        if lat_arr.size < 2:
            raise ValueError("A path needs at least two vertices.")
        if not (np.all(np.isfinite(lat_arr)) and np.all(np.isfinite(lon_arr))):
            raise ValueError("Path coordinates must be finite.")

        if cum_m is None:
            segments = haversine_m_array(lat_arr[:-1], lon_arr[:-1], lat_arr[1:], lon_arr[1:])
            cum_arr = np.concatenate(([0.0], np.cumsum(segments)))
        else:
            cum_arr = np.array(cum_m, dtype=np.float64)
            if cum_arr.shape != lat_arr.shape:
                raise ValueError("cum_m must have one entry per vertex.")
            if cum_arr[0] != 0.0 or np.any(np.diff(cum_arr) < 0.0):
                raise ValueError("cum_m must start at 0 and be non-decreasing.")

        for array in (lat_arr, lon_arr, cum_arr):
            array.flags.writeable = False
        self._lat: FloatArray = lat_arr
        self._lon: FloatArray = lon_arr
        self._cum_m: FloatArray = cum_arr

    @classmethod
    def from_points(cls, points: Sequence[tuple[float, float]]) -> Path:
        """Build a path from ``(lat, lon)`` pairs."""
        coordinates = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        return cls(coordinates[:, 0], coordinates[:, 1])

    # -- accessors ---------------------------------------------------------
    @property
    def lat(self) -> FloatArray:
        return self._lat

    @property
    def lon(self) -> FloatArray:
        return self._lon

    @property
    def cum_m(self) -> FloatArray:
        return self._cum_m

    @property
    def length_m(self) -> float:
        return float(self._cum_m[-1])

    @property
    def start(self) -> LatLon:
        return LatLon(float(self._lat[0]), float(self._lon[0]))

    @property
    def end(self) -> LatLon:
        return LatLon(float(self._lat[-1]), float(self._lon[-1]))

    def __len__(self) -> int:
        return int(self._lat.size)

    # -- derived paths -----------------------------------------------------
    def scaled_to(self, length_m: float) -> Path:
        """Rescale cumulative distances so the total equals ``length_m``.

        Routing engines measure length on the full-resolution road graph, while
        the decoded shape is a few metres shorter. Rescaling keeps checkpoint
        mileposts consistent with the distance the engine reports.
        """
        if length_m <= 0.0:
            raise ValueError("length_m must be positive.")
        if self.length_m == 0.0:
            raise ValueError("Cannot rescale a zero-length path.")
        return Path(self._lat, self._lon, self._cum_m * (length_m / self.length_m))

    def positions_at(self, distances_m: ArrayLike) -> tuple[FloatArray, FloatArray]:
        """Coordinates at the given along-path distances (clamped to the path)."""
        distances = np.clip(np.asarray(distances_m, dtype=np.float64), 0.0, self.length_m)
        return (
            np.interp(distances, self._cum_m, self._lat),
            np.interp(distances, self._cum_m, self._lon),
        )

    def position_at(self, distance_m: float) -> LatLon:
        lat, lon = self.positions_at(distance_m)
        return LatLon(float(lat), float(lon))

    def resampled(self, step_m: float) -> Path:
        """Equally spaced samples every ``step_m`` metres, always including the end."""
        if step_m <= 0.0:
            raise ValueError("step_m must be positive.")
        distances = np.arange(0.0, self.length_m, step_m)
        distances = np.append(distances, self.length_m)
        if distances.size < 2:  # zero-length path
            distances = np.array([0.0, self.length_m])
        lat, lon = self.positions_at(distances)
        return Path(lat, lon, distances)

    def simplified_indices(self, tolerance_m: float) -> IntArray:
        """Vertex indices kept by Douglas-Peucker simplification at ``tolerance_m``."""
        x, y = _project_local(self._lat, self._lon, reference_lat=float(np.mean(self._lat)))
        keep = _douglas_peucker(x, y, tolerance_m)
        return np.flatnonzero(keep).astype(np.int64)


def overlap_fraction(subject: Path, reference: Path, *, tolerance_m: float = 150.0) -> float:
    """Share of ``subject``'s length that runs within ~``tolerance_m`` of ``reference``.

    Both paths are resampled and hashed onto a square grid whose cell size is the
    tolerance; a subject sample overlaps when its cell or one of its 8 neighbours
    holds a reference sample (i.e. within roughly 1-2.8 tolerances). Linear time,
    and ample precision for telling distinct route alternatives apart.
    """
    subject_samples = subject.resampled(tolerance_m)
    reference_samples = reference.resampled(tolerance_m / 2.0)
    reference_lat = float(np.mean(np.concatenate((subject.lat, reference.lat))))
    grid = _CellGrid(tolerance_m, reference_lat)

    reference_cells = grid.cells(reference_samples.lat, reference_samples.lon)
    neighbourhood = np.unique(
        np.concatenate([grid.keys(reference_cells + offset) for offset in _NEIGHBOUR_OFFSETS])
    )
    subject_keys = grid.keys(grid.cells(subject_samples.lat, subject_samples.lon))
    # Each subject sample stands for one sampling step of length, except the end
    # point; the bias of one sample is negligible at these sample counts.
    return float(np.mean(np.isin(subject_keys, neighbourhood)))


def backtracking_fraction(
    path: Path, *, tolerance_m: float = 150.0, min_gap_m: float = 3_000.0
) -> float:
    """Share of the path that revisits ground it covered at least ``min_gap_m`` earlier.

    An out-and-back detour (typical of a badly placed via point) shows up as a
    second visit to the same cells far later along the path. Interchange loops
    and switchbacks are shorter than ``min_gap_m`` and are not flagged.
    """
    samples = path.resampled(tolerance_m)
    grid = _CellGrid(tolerance_m, float(np.mean(samples.lat)))
    cells = grid.cells(samples.lat, samples.lon)
    keys = grid.keys(cells)

    unique_keys, inverse = np.unique(keys, return_inverse=True)
    first_visit_m = np.full(unique_keys.size, np.inf)
    np.minimum.at(first_visit_m, inverse, samples.cum_m)

    earliest_nearby_m = np.full(keys.size, np.inf)
    for offset in _NEIGHBOUR_OFFSETS:
        neighbour_keys = grid.keys(cells + offset)
        positions = np.clip(np.searchsorted(unique_keys, neighbour_keys), 0, unique_keys.size - 1)
        found = unique_keys[positions] == neighbour_keys
        candidate = np.where(found, first_visit_m[positions], np.inf)
        earliest_nearby_m = np.minimum(earliest_nearby_m, candidate)

    revisits = (samples.cum_m - earliest_nearby_m) > min_gap_m
    return float(np.mean(revisits))


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------
_NEIGHBOUR_OFFSETS: Final = tuple(
    np.array([dx, dy], dtype=np.int64) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
)


def _project_local(
    lat: FloatArray, lon: FloatArray, *, reference_lat: float
) -> tuple[FloatArray, FloatArray]:
    """Equirectangular projection to metres around ``reference_lat``."""
    x = EARTH_RADIUS_M * math.cos(math.radians(reference_lat)) * np.radians(lon)
    y = EARTH_RADIUS_M * np.radians(lat)
    return x, y


class _CellGrid:
    """Square spatial hash in a local equirectangular projection."""

    # Cell indices stay far below 2**31 for any terrestrial coordinate and cell
    # size >= 1 m, so packing (x, y) into one int64 key is collision-free.
    _KEY_STRIDE: Final = 1 << 32

    def __init__(self, cell_m: float, reference_lat: float) -> None:
        if cell_m <= 0.0:
            raise ValueError("cell_m must be positive.")
        self._cell_m = cell_m
        self._reference_lat = reference_lat

    def cells(self, lat: FloatArray, lon: FloatArray) -> IntArray:
        x, y = _project_local(lat, lon, reference_lat=self._reference_lat)
        return np.stack((np.floor(x / self._cell_m), np.floor(y / self._cell_m)), axis=-1).astype(
            np.int64
        )

    def keys(self, cells: IntArray) -> IntArray:
        keys: IntArray = cells[..., 0] * self._KEY_STRIDE + cells[..., 1]
        return keys


def _douglas_peucker(x: FloatArray, y: FloatArray, tolerance: float) -> NDArray[np.bool_]:
    """Iterative Douglas-Peucker; distances are to the segment, not the infinite line."""
    count = x.size
    keep = np.zeros(count, dtype=np.bool_)
    keep[0] = keep[-1] = True
    stack = [(0, count - 1)]
    while stack:
        start, end = stack.pop()
        if end - start < 2:
            continue
        inner_x = x[start + 1 : end]
        inner_y = y[start + 1 : end]
        dx, dy = x[end] - x[start], y[end] - y[start]
        length_sq = dx * dx + dy * dy
        if length_sq == 0.0:
            distances = np.hypot(inner_x - x[start], inner_y - y[start])
        else:
            t = np.clip(((inner_x - x[start]) * dx + (inner_y - y[start]) * dy) / length_sq, 0, 1)
            distances = np.hypot(inner_x - (x[start] + t * dx), inner_y - (y[start] + t * dy))
        farthest = int(np.argmax(distances))
        if distances[farthest] > tolerance:
            split = start + 1 + farthest
            keep[split] = True
            stack.append((start, split))
            stack.append((split, end))
    return keep

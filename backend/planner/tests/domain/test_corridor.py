"""Corridor grid: Mercator lattice alignment, coverage and the cell budget."""

from __future__ import annotations

import numpy as np
import pytest

from planner.domain.corridor import (
    RESOLUTION_LADDER_DEG,
    build_corridor_grid,
    latitude_from_mercator_y,
    mercator_y,
)
from planner.domain.geo import Path, haversine_m_array

RADIUS_M = 40_000.0


def chicago_to_omaha() -> Path:
    return Path.from_points([(41.88, -87.63), (41.6, -90.6), (41.59, -93.6), (41.26, -95.94)])


def test_mercator_round_trip() -> None:
    lat = np.array([-60.0, -10.0, 0.0, 33.3, 48.9, 70.0])
    np.testing.assert_allclose(latitude_from_mercator_y(mercator_y(lat)), lat, atol=1e-9)


def test_grid_respects_budget_and_uses_a_ladder_resolution() -> None:
    grid = build_corridor_grid([chicago_to_omaha()], radius_m=RADIUS_M, max_cells=150)

    assert grid.resolution_deg in RESOLUTION_LADDER_DEG
    assert 0 < grid.active.size <= 150
    assert np.all(np.diff(grid.active) > 0)  # sorted and unique
    assert grid.active.max() < grid.rows * grid.columns


def test_active_cells_cover_the_path_and_stay_within_the_corridor() -> None:
    path = chicago_to_omaha()
    grid = build_corridor_grid([path], radius_m=RADIUS_M, max_cells=300)
    lat, lon = grid.centers(grid.active)

    samples = path.resampled(1_000.0)
    distances = haversine_m_array(lat[:, None], lon[:, None], samples.lat, samples.lon).min(axis=1)
    assert distances.max() <= RADIUS_M + 2_000.0  # sampling step tolerance

    # The lattice cell containing every point of the path is active.
    rows = grid.top_row - np.floor(mercator_y(samples.lat) / grid.resolution_deg).astype(np.int64)
    columns = np.floor(samples.lon / grid.resolution_deg).astype(np.int64) - grid.first_column
    assert np.isin(rows * grid.columns + columns, grid.active).all()


def test_grid_window_has_a_margin_and_bounds_contain_all_centres() -> None:
    grid = build_corridor_grid([chicago_to_omaha()], radius_m=RADIUS_M, max_cells=200)
    lat, lon = grid.centers(grid.active)
    rows, columns = np.divmod(grid.active, grid.columns)

    assert rows.min() >= 1
    assert rows.max() <= grid.rows - 2
    assert columns.min() >= 1
    assert columns.max() <= grid.columns - 2
    assert grid.south < lat.min() < lat.max() < grid.north
    assert grid.west < lon.min() < lon.max() < grid.east


def test_cells_lie_on_a_global_lattice() -> None:
    grid = build_corridor_grid([chicago_to_omaha()], radius_m=RADIUS_M, max_cells=200)
    _, lon = grid.centers(grid.active)
    steps = lon / grid.resolution_deg - 0.5

    np.testing.assert_allclose(steps, np.round(steps), atol=1e-9)


def test_tighter_budget_coarsens_the_grid() -> None:
    fine = build_corridor_grid([chicago_to_omaha()], radius_m=RADIUS_M, max_cells=400)
    coarse = build_corridor_grid([chicago_to_omaha()], radius_m=RADIUS_M, max_cells=40)

    assert coarse.resolution_deg > fine.resolution_deg
    assert coarse.active.size <= 40


def test_invalid_arguments() -> None:
    with pytest.raises(ValueError, match="path"):
        build_corridor_grid([], radius_m=RADIUS_M, max_cells=10)
    with pytest.raises(ValueError, match="positive"):
        build_corridor_grid([chicago_to_omaha()], radius_m=0.0, max_cells=10)

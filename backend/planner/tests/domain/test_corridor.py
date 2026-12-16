"""Corridor grid: Mercator lattice alignment, coverage, gap closing and the cell budget."""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from planner.domain.corridor import (
    RESOLUTION_LADDER_DEG,
    build_corridor_grid,
    close_narrow_gaps,
    latitude_from_mercator_y,
    mercator_y,
)
from planner.domain.geo import EARTH_RADIUS_M, Path, haversine_m_array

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
    # Gap closing may add cells next to the corridor: allow one cell diagonal,
    # plus the sampling step.
    cell_m = math.radians(grid.resolution_deg) * EARTH_RADIUS_M * math.cos(math.radians(41.0))
    assert distances.max() <= RADIUS_M + math.sqrt(2.0) * cell_m + 2_000.0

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


def strand(row: int, columns: range = range(10)) -> set[tuple[int, int]]:
    return {(column, row) for column in columns}


@pytest.mark.parametrize("gap", [1, 2])
def test_closing_fills_narrow_strips_between_strands(gap: int) -> None:
    cells = strand(0) | strand(gap + 1)
    closed = close_narrow_gaps(cells)

    for row in range(1, gap + 1):
        assert strand(row, range(1, 9)) <= closed  # interior of the strip
    assert closed - cells <= {(c, r) for c in range(10) for r in range(1, gap + 1)}


def test_closing_keeps_wider_separations_apart() -> None:
    cells = strand(0) | strand(4)  # three empty rows between the strands
    assert close_narrow_gaps(cells) == cells


def test_closing_fills_a_notch_in_a_corridor_edge() -> None:
    cells = (strand(0) | strand(1) | strand(2)) - {(5, 1)}  # a one-cell hole
    assert (5, 1) not in cells
    assert close_narrow_gaps(cells) == cells | {(5, 1)}


def test_corridor_of_nearby_parallel_routes_has_no_hole_between_them() -> None:
    north = Path.from_points([(41.0, -100.0), (41.0, -97.0)])
    south = Path.from_points([(40.2, -100.0), (40.2, -97.0)])
    grid = build_corridor_grid([north, south], radius_m=30_000.0, max_cells=400)

    active = set(grid.active.tolist())
    rows = {cell // grid.columns for cell in grid.active.tolist()}
    middle_column = grid.columns // 2
    assert all(row * grid.columns + middle_column in active for row in range(min(rows), max(rows)))


cell_sets = st.sets(st.tuples(st.integers(-6, 6), st.integers(-6, 6)), min_size=1, max_size=60)


@given(cell_sets)
def test_closing_is_extensive_and_idempotent(cells: set[tuple[int, int]]) -> None:
    closed = close_narrow_gaps(cells)

    assert cells <= closed
    assert close_narrow_gaps(closed) == closed


def test_closing_of_nothing_is_nothing() -> None:
    assert close_narrow_gaps(set()) == set()

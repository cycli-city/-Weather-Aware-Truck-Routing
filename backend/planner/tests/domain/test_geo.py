"""Geometry: distances, path interpolation, simplification and overlap heuristics."""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from planner.domain import polyline
from planner.domain.geo import (
    EARTH_RADIUS_M,
    LatLon,
    Path,
    backtracking_fraction,
    destination_point,
    haversine_m,
    initial_bearing_deg,
    overlap_fraction,
)

ONE_DEGREE_M = math.radians(1.0) * EARTH_RADIUS_M  # ≈ 111.195 km


def east_west_path(length_km: float, *, lat: float = 0.0, points: int = 50) -> Path:
    """A straight path heading east along a parallel (on the equator by default)."""
    degrees = length_km * 1000.0 / (ONE_DEGREE_M * math.cos(math.radians(lat)))
    lon = np.linspace(-90.0, -90.0 + degrees, points)
    return Path(np.full(points, lat), lon)


class TestPolyline:
    def test_reference_vector_from_the_algorithm_specification(self) -> None:
        points = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
        encoded = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"

        assert polyline.encode(points, precision=5) == encoded
        assert polyline.decode(encoded, precision=5) == points

    def test_empty(self) -> None:
        assert polyline.decode("") == []
        assert polyline.encode([]) == ""

    @pytest.mark.parametrize("broken", ["_p~iF", "_p~iF~ps|", "!!!"])
    def test_malformed_input_is_rejected(self, broken: str) -> None:
        with pytest.raises(ValueError, match="polyline"):
            polyline.decode(broken, precision=5)

    @given(
        st.lists(
            st.tuples(
                st.floats(min_value=-90, max_value=90, allow_nan=False),
                st.floats(min_value=-180, max_value=180, allow_nan=False),
            ),
            max_size=50,
        )
    )
    def test_round_trip_within_precision(self, points: list[tuple[float, float]]) -> None:
        decoded = polyline.decode(polyline.encode(points))
        assert len(decoded) == len(points)
        for (lat, lon), (decoded_lat, decoded_lon) in zip(points, decoded, strict=True):
            assert decoded_lat == pytest.approx(lat, abs=1e-6)
            assert decoded_lon == pytest.approx(lon, abs=1e-6)


class TestDistances:
    def test_one_degree_of_longitude_on_the_equator(self) -> None:
        assert haversine_m(LatLon(0, 0), LatLon(0, 1)) == pytest.approx(ONE_DEGREE_M)

    def test_known_city_pair(self) -> None:
        chicago, denver = LatLon(41.8781, -87.6298), LatLon(39.7392, -104.9903)
        assert haversine_m(chicago, denver) == pytest.approx(1_476_000, rel=0.005)

    @given(
        st.floats(min_value=-60, max_value=60),
        st.floats(min_value=-170, max_value=170),
        st.floats(min_value=0, max_value=360, exclude_max=True),
        st.floats(min_value=1, max_value=500_000),
    )
    def test_destination_point_round_trip(
        self, lat: float, lon: float, bearing: float, distance: float
    ) -> None:
        origin = LatLon(lat, lon)
        target = destination_point(origin, bearing, distance)

        assert haversine_m(origin, target) == pytest.approx(distance, rel=1e-6)
        heading = initial_bearing_deg(origin, target)
        assert math.cos(math.radians(heading - bearing)) == pytest.approx(1.0, abs=1e-6)

    @pytest.mark.parametrize(("lat", "lon"), [(91.0, 0.0), (0.0, 181.0), (math.nan, 0.0)])
    def test_invalid_coordinates_are_rejected(self, lat: float, lon: float) -> None:
        with pytest.raises(ValueError, match="out of range"):
            LatLon(lat, lon)


class TestPath:
    def test_cumulative_distance_and_interpolation(self) -> None:
        path = Path.from_points([(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)])

        assert path.length_m == pytest.approx(2 * ONE_DEGREE_M)
        middle = path.position_at(ONE_DEGREE_M * 1.5)
        assert (middle.lat, middle.lon) == pytest.approx((0.0, 1.5))

    def test_positions_are_clamped_to_the_path(self) -> None:
        path = Path.from_points([(0.0, 0.0), (0.0, 1.0)])

        assert path.position_at(-5.0) == path.start
        assert path.position_at(path.length_m * 2) == path.end

    def test_scaling_preserves_shape(self) -> None:
        path = Path.from_points([(0.0, 0.0), (0.0, 1.0), (0.0, 3.0)])
        scaled = path.scaled_to(300.0)

        assert scaled.length_m == pytest.approx(300.0)
        assert scaled.cum_m[1] == pytest.approx(100.0)
        np.testing.assert_array_equal(scaled.lat, path.lat)

    def test_resampling_includes_both_ends_with_even_spacing(self) -> None:
        path = east_west_path(10.0)
        samples = path.resampled(3_000.0)

        np.testing.assert_allclose(samples.cum_m, [0, 3000, 6000, 9000, path.length_m])
        assert samples.end.lon == pytest.approx(path.end.lon)

    def test_simplification_drops_collinear_points_but_keeps_corners(self) -> None:
        straight = east_west_path(50.0, points=200)
        assert straight.simplified_indices(5.0).tolist() == [0, 199]

        corner = Path.from_points([(0.0, 0.0), (0.0, 0.5), (0.0, 1.0), (0.5, 1.0), (1.0, 1.0)])
        assert corner.simplified_indices(10.0).tolist() == [0, 2, 4]

    def test_arrays_are_immutable(self) -> None:
        path = east_west_path(1.0)
        with pytest.raises(ValueError, match="read-only"):
            path.lat[0] = 5.0

    @pytest.mark.parametrize(
        ("lat", "lon", "message"),
        [([0.0], [0.0], "two vertices"), ([0.0, 1.0], [0.0], "equal length")],
    )
    def test_invalid_paths_are_rejected(
        self, lat: list[float], lon: list[float], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            Path(lat, lon)


class TestOverlap:
    def test_identical_paths_fully_overlap(self) -> None:
        path = east_west_path(20.0)
        assert overlap_fraction(path, path) == pytest.approx(1.0)

    def test_parallel_paths_far_apart_do_not_overlap(self) -> None:
        north = east_west_path(20.0, lat=0.05)  # ~5.5 km apart
        assert overlap_fraction(east_west_path(20.0), north) == 0.0

    def test_partial_overlap_is_proportional_to_shared_length(self) -> None:
        reference = east_west_path(20.0)
        # Shares the first 10 km of the reference, then turns 10 km due north.
        subject = Path.from_points([(0.0, -90.0), (0.0, -89.91), (0.09, -89.91)])

        assert overlap_fraction(subject, reference) == pytest.approx(0.5, abs=0.05)

    def test_straight_path_does_not_backtrack(self) -> None:
        assert backtracking_fraction(east_west_path(40.0)) == 0.0

    def test_out_and_back_detour_is_detected(self) -> None:
        # 10 km east, then 5 km back west on the same line: the return leg
        # revisits ground covered more than 3 km earlier.
        detour = Path.from_points([(0.0, -90.0), (0.0, -89.91), (0.0, -89.955)])
        fraction = backtracking_fraction(detour)

        assert 0.15 < fraction < 0.35

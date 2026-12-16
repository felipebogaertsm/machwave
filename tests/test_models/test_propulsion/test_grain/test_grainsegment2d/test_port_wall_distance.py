"""The 2D regression starts from the signed distance to the port wall.

Ignition perimeters and port areas are checked against closed forms.
"""

import math

import numpy as np
import pytest

import machwave.core.conversions as conversions
import machwave.core.signed_distance as signed_distance
import machwave.models.grain as grain_models
import machwave.models.grain.fmm as grain_fmm
from tests.factories import (
    DGrainSegmentFactory,
    MultiPortGrainSegmentFactory,
    RodAndTubeGrainSegmentFactory,
    StarGrainSegmentFactory,
    WagonWheelGrainSegmentFactory,
)

OUTER_DIAMETER = 0.1
OUTER_RADIUS = OUTER_DIAMETER / 2
PORT_DIAMETER = 0.03071
SLOT_WIDTH = 0.01237
SLOT_LENGTH = 0.04113

STAR_POINTS = 5
STAR_POINT_LENGTH = 0.035
STAR_POINT_WIDTH = 0.01
# each reference star point extends past the grain center, so the points overlap there
# [fraction of the outer radius]
STAR_POINT_OVERLAP_PAST_CENTER = 0.025
WAGON_WHEEL_CORE_DIAMETER = 0.02
WAGON_WHEEL_PORTS = 4
WAGON_WHEEL_PORT_INNER_DIAMETER = 0.03
WAGON_WHEEL_PORT_OUTER_DIAMETER = 0.06
WAGON_WHEEL_PORT_ANGULAR_WIDTH = 30.0
MULTI_PORT_DIAMETER = 0.015
MULTI_PORT_RADIAL_COUNT = 3
MULTI_PORT_LEVEL_COUNT = 2
D_GRAIN_SLOT_OFFSET = 0.02
# the slot face meets the casing at 16 to 19 degrees, at different points of a cell
D_GRAIN_SLOT_OFFSET_NEAR_CASING = 0.048
D_GRAIN_SLOT_OFFSETS_NEAR_CASING = (0.0473, D_GRAIN_SLOT_OFFSET_NEAR_CASING, 0.0481)
D_GRAIN_WEB_DISTANCE_NEAR_CASING = 0.002
ROD_OUTER_DIAMETER = 0.01
TUBE_INNER_DIAMETER = 0.03

# measured at 801 nodes: circle -0.0004%, slot -0.14%, circle with exposed casing
# -0.0001%
FINE_PERIMETER_TOLERANCE = 0.005
# measured at 400 and 401 nodes: wagon wheel -0.52%, multi-port, D grain and
# rod-and-tube under 0.05%
PERIMETER_TOLERANCE = 0.01
# star tips narrower than a node spacing are cut off: -1.9% at 400 nodes
STAR_PERIMETER_TOLERANCE = 0.02
# measured at 401 nodes: -0.006%
PORT_AREA_TOLERANCE = 1e-4
# a quarter-cell shift of the wall changes the perimeter error by 0.00001%
WALL_SHIFT_TOLERANCE = 1e-5
# measured at 401 nodes: -0.52%, the sliver thinner than a cell is cut off
NEAR_CASING_PORT_AREA_TOLERANCE = 0.01
# measured from 400 to 801 nodes: 0.37% at ignition, 1.3% at 2 mm web distance
NEAR_CASING_PERIMETER_TOLERANCE = 0.02
SECOND_ORDER = 2.0
# measured orders, odd and even grids: circle 2.00 to 2.01, circle with exposed casing
# 2.00 to 2.01
ORDER_OF_ACCURACY_TOLERANCE = 0.1
ODD_GRID_RESOLUTIONS = (201, 401, 801)
EVEN_GRID_RESOLUTIONS = (200, 400, 800)
PERIMETER_GRID_RESOLUTIONS = (401, 400)
FINE_GRID_RESOLUTIONS = (801, 800)
NEAR_CASING_GRID_RESOLUTIONS = (400, 401, 800, 801)
PORT_AREA_GRID_RESOLUTION = 401
MASK_CHECK_GRID_RESOLUTION = 201
WALL_SHIFT_GRID_RESOLUTION = 401
WALL_ON_NODES_PORT_RADIUS_IN_CELLS = 60
QUARTER_CELL = 0.25
# the reference port regions and the port wall distance agree one node spacing from
# the wall at this resolution
SIGN_CHECK_GRID_RESOLUTION = 401


class _CircularPortSegment(grain_fmm.FMMGrainSegment2D):
    def __init__(self, port_diameter=PORT_DIAMETER, **kwargs):
        self.port_diameter = port_diameter
        super().__init__(**kwargs)

    def get_port_wall_distance(self):
        map_x, map_y = self.get_coordinate_grids()
        return signed_distance.get_circle(
            map_x, map_y, (0.0, 0.0), self.normalize(self.port_diameter) / 2
        )


class _SlotPortSegment(grain_fmm.FMMGrainSegment2D):
    def get_port_wall_distance(self):
        map_x, map_y = self.get_coordinate_grids()
        half_width = self.normalize(SLOT_WIDTH) / 2
        half_length = self.normalize(SLOT_LENGTH) / 2
        return signed_distance.get_polygon(
            map_x,
            map_y,
            [
                (-half_length, -half_width),
                (half_length, -half_width),
                (half_length, half_width),
                (-half_length, half_width),
            ],
        )


def _get_ignition_perimeter_error(segment, exact_perimeter):
    return segment.get_core_perimeter(0.0) / exact_perimeter - 1


def _build_star(grid_resolution):
    return StarGrainSegmentFactory.build(
        outer_diameter=OUTER_DIAMETER,
        number_of_points=STAR_POINTS,
        point_length=STAR_POINT_LENGTH,
        point_width=STAR_POINT_WIDTH,
        grid_resolution=grid_resolution,
    )


def _build_wagon_wheel(grid_resolution):
    return WagonWheelGrainSegmentFactory.build(
        outer_diameter=OUTER_DIAMETER,
        core_diameter=WAGON_WHEEL_CORE_DIAMETER,
        number_of_ports=WAGON_WHEEL_PORTS,
        port_inner_diameter=WAGON_WHEEL_PORT_INNER_DIAMETER,
        port_outer_diameter=WAGON_WHEEL_PORT_OUTER_DIAMETER,
        port_angular_width=WAGON_WHEEL_PORT_ANGULAR_WIDTH,
        grid_resolution=grid_resolution,
    )


def _build_multi_port(grid_resolution):
    return MultiPortGrainSegmentFactory.build(
        outer_diameter=OUTER_DIAMETER,
        port_diameter=MULTI_PORT_DIAMETER,
        port_radial_count=MULTI_PORT_RADIAL_COUNT,
        port_level_count=MULTI_PORT_LEVEL_COUNT,
        grid_resolution=grid_resolution,
    )


def _build_d_grain(grid_resolution, slot_offset=D_GRAIN_SLOT_OFFSET, **overrides):
    return DGrainSegmentFactory.build(
        outer_diameter=OUTER_DIAMETER,
        slot_offset=slot_offset,
        grid_resolution=grid_resolution,
        **overrides,
    )


def _build_rod_and_tube(grid_resolution, **overrides):
    return RodAndTubeGrainSegmentFactory.build(
        outer_diameter=OUTER_DIAMETER,
        rod_outer_diameter=ROD_OUTER_DIAMETER,
        tube_inner_diameter=TUBE_INNER_DIAMETER,
        grid_resolution=grid_resolution,
        **overrides,
    )


def _get_star_perimeter():
    """Tip to inner vertex, where the sides of neighbouring points cross, 2N times."""
    half_angle = math.pi / STAR_POINTS
    half_width = STAR_POINT_WIDTH / 2
    inner_vertex_radius = half_width / (
        math.sin(half_angle) + half_width / STAR_POINT_LENGTH * math.cos(half_angle)
    )
    side = math.hypot(
        STAR_POINT_LENGTH - inner_vertex_radius * math.cos(half_angle),
        inner_vertex_radius * math.sin(half_angle),
    )
    return 2 * STAR_POINTS * side


def _get_wagon_wheel_perimeter():
    inner_radius = WAGON_WHEEL_PORT_INNER_DIAMETER / 2
    outer_radius = WAGON_WHEEL_PORT_OUTER_DIAMETER / 2
    half_angle = conversions.convert_degrees_to_radians(
        WAGON_WHEEL_PORT_ANGULAR_WIDTH / 2
    )
    port_perimeter = 2 * (outer_radius - inner_radius) + 2 * half_angle * (
        outer_radius + inner_radius
    )
    return math.pi * WAGON_WHEEL_CORE_DIAMETER + WAGON_WHEEL_PORTS * port_perimeter


def _get_multi_port_perimeter():
    distinct_ports = 1 + MULTI_PORT_RADIAL_COUNT * (MULTI_PORT_LEVEL_COUNT - 1)
    return distinct_ports * math.pi * MULTI_PORT_DIAMETER


def _get_d_grain_perimeter(slot_offset=D_GRAIN_SLOT_OFFSET, web_distance=0.0):
    """Chord of the slot face, plus an arc around each end where it meets the casing."""
    half_chord = math.sqrt(OUTER_RADIUS**2 - slot_offset**2)
    end_angle = math.atan2(half_chord, slot_offset) + math.acos(
        -web_distance / (2 * OUTER_RADIUS)
    )
    return 2 * half_chord + 2 * web_distance * (math.pi - end_angle)


def _get_rod_and_tube_perimeter():
    return math.pi * (ROD_OUTER_DIAMETER + TUBE_INNER_DIAMETER)


def _get_observed_orders(errors):
    return [math.log2(coarse / fine) for coarse, fine in zip(errors[:-1], errors[1:])]


def _is_in_star_port(x, y):
    point_length = STAR_POINT_LENGTH / OUTER_RADIUS
    point_width = STAR_POINT_WIDTH / OUTER_RADIUS
    radius = np.hypot(x, y)
    in_port = np.zeros_like(x, dtype=bool)
    for i in range(STAR_POINTS):
        theta = 2 * np.pi / STAR_POINTS * i
        across = np.abs(np.cos(theta) * x + np.sin(theta) * y)
        along = np.sin(theta) * x - np.cos(theta) * y
        in_port |= (across < point_width / 2 * (1 - radius / point_length)) & (
            along > -STAR_POINT_OVERLAP_PAST_CENTER
        )
    return in_port


def _is_in_wagon_wheel_port(x, y):
    radius = np.hypot(x, y)
    in_port = radius < WAGON_WHEEL_CORE_DIAMETER / OUTER_DIAMETER
    angle = np.arctan2(y, x)
    for port_index in range(WAGON_WHEEL_PORTS):
        center_angle = 2 * np.pi * port_index / WAGON_WHEEL_PORTS
        angle_from_center = np.abs((angle - center_angle + np.pi) % (2 * np.pi) - np.pi)
        in_port |= (
            (radius > WAGON_WHEEL_PORT_INNER_DIAMETER / OUTER_DIAMETER)
            & (radius < WAGON_WHEEL_PORT_OUTER_DIAMETER / OUTER_DIAMETER)
            & (
                angle_from_center
                < conversions.convert_degrees_to_radians(
                    WAGON_WHEEL_PORT_ANGULAR_WIDTH / 2
                )
            )
        )
    return in_port


def _is_in_multi_port(x, y):
    in_port = np.zeros_like(x, dtype=bool)
    for radial_index in range(MULTI_PORT_RADIAL_COUNT):
        angle = 2 * np.pi * radial_index / MULTI_PORT_RADIAL_COUNT
        for level in range(MULTI_PORT_LEVEL_COUNT):
            center_distance = level / MULTI_PORT_LEVEL_COUNT
            in_port |= (
                np.hypot(
                    x - center_distance * np.cos(angle),
                    y - center_distance * np.sin(angle),
                )
                < MULTI_PORT_DIAMETER / OUTER_DIAMETER
            )
    return in_port


def _is_in_d_grain_port(x, y):
    return x > D_GRAIN_SLOT_OFFSET / OUTER_RADIUS


def _is_in_rod_and_tube_port(x, y):
    radius = np.hypot(x, y)
    return (radius > ROD_OUTER_DIAMETER / OUTER_DIAMETER) & (
        radius < TUBE_INNER_DIAMETER / OUTER_DIAMETER
    )


def _get_port_nodes_past_the_casing(segment):
    map_x, map_y = segment.get_coordinate_grids()
    casing_distance = np.hypot(map_x, map_y) - 1.0
    return (
        (casing_distance > 0.0)
        & (casing_distance < segment.normalize(segment.get_radial_grid_spacing()))
        & (segment.get_port_wall_distance() < 0.0)
    )


@pytest.mark.parametrize(
    ("build", "is_in_port"),
    [
        (_build_star, _is_in_star_port),
        (_build_wagon_wheel, _is_in_wagon_wheel_port),
        (_build_multi_port, _is_in_multi_port),
        (_build_d_grain, _is_in_d_grain_port),
        (_build_rod_and_tube, _is_in_rod_and_tube_port),
    ],
)
def test_port_wall_distance_is_negative_in_the_port_away_from_the_wall(
    build, is_in_port
):
    segment = build(SIGN_CHECK_GRID_RESOLUTION)
    map_x, map_y = segment.get_coordinate_grids()
    port_wall_distance = segment.get_port_wall_distance()
    away_from_wall = np.abs(port_wall_distance) > segment.normalize(
        segment.get_radial_grid_spacing()
    )

    np.testing.assert_array_equal(
        (port_wall_distance < 0)[away_from_wall],
        is_in_port(map_x, map_y)[away_from_wall],
    )


@pytest.mark.parametrize("grid_resolution", FINE_GRID_RESOLUTIONS)
def test_circular_port_matches_the_exact_perimeter(grid_resolution):
    segment = _CircularPortSegment(
        length=1.0, outer_diameter=OUTER_DIAMETER, grid_resolution=grid_resolution
    )

    assert segment.get_core_perimeter(0.0) == pytest.approx(
        math.pi * PORT_DIAMETER, rel=FINE_PERIMETER_TOLERANCE
    )


@pytest.mark.parametrize("grid_resolution", FINE_GRID_RESOLUTIONS)
def test_circular_port_with_exposed_casing_burns_port_and_casing(grid_resolution):
    segment = _CircularPortSegment(
        length=1.0,
        outer_diameter=OUTER_DIAMETER,
        inhibited_surfaces=grain_models.InhibitedSurfaces(outer_surface=False),
        grid_resolution=grid_resolution,
    )

    assert segment.get_core_perimeter(0.0) == pytest.approx(
        math.pi * (PORT_DIAMETER + OUTER_DIAMETER), rel=FINE_PERIMETER_TOLERANCE
    )


@pytest.mark.parametrize(
    "grid_resolutions", [ODD_GRID_RESOLUTIONS, EVEN_GRID_RESOLUTIONS]
)
def test_circle_ignition_perimeter_converges_at_second_order(grid_resolutions):
    errors = [
        _get_ignition_perimeter_error(
            _CircularPortSegment(
                length=1.0,
                outer_diameter=OUTER_DIAMETER,
                grid_resolution=grid_resolution,
            ),
            math.pi * PORT_DIAMETER,
        )
        for grid_resolution in grid_resolutions
    ]

    assert _get_observed_orders(errors) == pytest.approx(
        [SECOND_ORDER] * 2, abs=ORDER_OF_ACCURACY_TOLERANCE
    )


@pytest.mark.parametrize(
    "grid_resolutions", [ODD_GRID_RESOLUTIONS, EVEN_GRID_RESOLUTIONS]
)
def test_circle_with_exposed_casing_converges_at_second_order(grid_resolutions):
    errors = [
        _get_ignition_perimeter_error(
            _CircularPortSegment(
                length=1.0,
                outer_diameter=OUTER_DIAMETER,
                inhibited_surfaces=grain_models.InhibitedSurfaces(outer_surface=False),
                grid_resolution=grid_resolution,
            ),
            math.pi * (PORT_DIAMETER + OUTER_DIAMETER),
        )
        for grid_resolution in grid_resolutions
    ]

    assert _get_observed_orders(errors) == pytest.approx(
        [SECOND_ORDER] * 2, abs=ORDER_OF_ACCURACY_TOLERANCE
    )


@pytest.mark.parametrize(
    "grid_resolutions", [ODD_GRID_RESOLUTIONS, EVEN_GRID_RESOLUTIONS]
)
def test_slot_ignition_perimeter_gets_closer_to_the_exact_one(grid_resolutions):
    errors = [
        abs(
            _get_ignition_perimeter_error(
                _SlotPortSegment(
                    length=1.0,
                    outer_diameter=OUTER_DIAMETER,
                    grid_resolution=grid_resolution,
                ),
                2 * (SLOT_WIDTH + SLOT_LENGTH),
            )
        )
        for grid_resolution in grid_resolutions
    ]

    assert errors[0] > errors[1] > errors[2]
    assert errors[2] < FINE_PERIMETER_TOLERANCE


@pytest.mark.parametrize(
    ("build", "exact_perimeter", "tolerance"),
    [
        (_build_wagon_wheel, _get_wagon_wheel_perimeter(), PERIMETER_TOLERANCE),
        (_build_multi_port, _get_multi_port_perimeter(), PERIMETER_TOLERANCE),
        (_build_d_grain, _get_d_grain_perimeter(), PERIMETER_TOLERANCE),
        (_build_rod_and_tube, _get_rod_and_tube_perimeter(), PERIMETER_TOLERANCE),
        (_build_star, _get_star_perimeter(), STAR_PERIMETER_TOLERANCE),
    ],
)
@pytest.mark.parametrize("grid_resolution", PERIMETER_GRID_RESOLUTIONS)
def test_ignition_perimeter_matches_the_exact_one(
    build, exact_perimeter, tolerance, grid_resolution
):
    assert build(grid_resolution).get_core_perimeter(0.0) == pytest.approx(
        exact_perimeter, rel=tolerance
    )


def test_initial_port_area_of_a_circle_matches_the_exact_one():
    segment = _CircularPortSegment(
        length=1.0,
        outer_diameter=OUTER_DIAMETER,
        grid_resolution=PORT_AREA_GRID_RESOLUTION,
    )

    assert segment.get_initial_port_area() == pytest.approx(
        math.pi * PORT_DIAMETER**2 / 4, rel=PORT_AREA_TOLERANCE
    )


def test_wall_on_grid_nodes_traces_like_a_wall_between_them():
    grid_spacing = OUTER_DIAMETER / (WALL_SHIFT_GRID_RESOLUTION - 1)
    errors = []
    for port_radius_in_cells in (
        WALL_ON_NODES_PORT_RADIUS_IN_CELLS,
        WALL_ON_NODES_PORT_RADIUS_IN_CELLS + QUARTER_CELL,
    ):
        port_radius = port_radius_in_cells * grid_spacing
        segment = _CircularPortSegment(
            port_diameter=2 * port_radius,
            length=1.0,
            outer_diameter=OUTER_DIAMETER,
            grid_resolution=WALL_SHIFT_GRID_RESOLUTION,
        )
        errors.append(_get_ignition_perimeter_error(segment, 2 * math.pi * port_radius))

    assert errors[0] == pytest.approx(errors[1], abs=WALL_SHIFT_TOLERANCE)


def test_propellant_enclosed_by_an_inhibited_port_stays_masked():
    segment = _build_rod_and_tube(
        MASK_CHECK_GRID_RESOLUTION,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, inner_surface=True
        ),
    )
    map_x, map_y = segment.get_coordinate_grids()
    in_rod = np.hypot(map_x, map_y) < ROD_OUTER_DIAMETER / OUTER_DIAMETER

    assert np.all(np.ma.getmaskarray(segment.get_regression_map())[in_rod])


def test_d_grain_slot_near_the_casing_is_clipped_at_the_casing():
    slot_offset = D_GRAIN_SLOT_OFFSET_NEAR_CASING
    exact_port_area = OUTER_RADIUS**2 * math.acos(
        slot_offset / OUTER_RADIUS
    ) - slot_offset * math.sqrt(OUTER_RADIUS**2 - slot_offset**2)

    segment = _build_d_grain(PORT_AREA_GRID_RESOLUTION, slot_offset=slot_offset)
    assert segment.get_initial_port_area() == pytest.approx(
        exact_port_area, rel=NEAR_CASING_PORT_AREA_TOLERANCE
    )


@pytest.mark.parametrize("web_distance", [0.0, D_GRAIN_WEB_DISTANCE_NEAR_CASING])
@pytest.mark.parametrize("slot_offset", D_GRAIN_SLOT_OFFSETS_NEAR_CASING)
@pytest.mark.parametrize("grid_resolution", NEAR_CASING_GRID_RESOLUTIONS)
def test_d_grain_slot_near_the_casing_matches_the_exact_perimeter(
    grid_resolution, slot_offset, web_distance
):
    segment = _build_d_grain(grid_resolution, slot_offset=slot_offset)

    assert segment.get_core_perimeter(web_distance) == pytest.approx(
        _get_d_grain_perimeter(slot_offset, web_distance),
        rel=NEAR_CASING_PERIMETER_TOLERANCE,
    )


def test_port_nodes_past_an_inhibited_casing_are_solved_then_masked():
    segment = _build_d_grain(
        PORT_AREA_GRID_RESOLUTION, slot_offset=D_GRAIN_SLOT_OFFSET_NEAR_CASING
    )
    port_nodes_past_the_casing = _get_port_nodes_past_the_casing(segment)

    assert port_nodes_past_the_casing.any()
    assert not np.ma.getmaskarray(segment.get_masked_face())[
        port_nodes_past_the_casing
    ].any()
    assert np.ma.getmaskarray(segment.get_regression_map())[
        port_nodes_past_the_casing
    ].all()


def test_inhibited_port_leaves_nodes_past_an_exposed_casing_unmasked():
    segment = _build_d_grain(
        PORT_AREA_GRID_RESOLUTION,
        slot_offset=D_GRAIN_SLOT_OFFSET_NEAR_CASING,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, inner_surface=True
        ),
    )
    port_nodes_past_the_casing = _get_port_nodes_past_the_casing(segment)

    assert port_nodes_past_the_casing.any()
    assert not np.ma.getmaskarray(segment.get_masked_face())[
        port_nodes_past_the_casing
    ].any()

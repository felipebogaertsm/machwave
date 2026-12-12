"""2D segments start the regression from the signed distance to the port wall.

Exact perimeters and areas are closed-form for the port shapes. Diameters and offsets
fall between the nodes of every grid used here unless a test says otherwise.
"""

import functools
import math

import numpy as np
import pytest
from scipy.ndimage import distance_transform_edt

import machwave.models.grain as grain_models
import machwave.models.grain.fmm.contours as fmm_contours
import machwave.models.grain.geometries as grain_geometries

LENGTH = 0.2
OUTER_DIAMETER = 0.1
OUTER_RADIUS = 0.5 * OUTER_DIAMETER
CIRCLE_DIAMETER = 0.03071
SLOT_OFFSET = 0.01937
STAR_POINT_COUNT = 5
STAR_POINT_LENGTH = 0.035
STAR_POINT_WIDTH = 0.012
WAGON_WHEEL = dict(
    core_diameter=0.02071,
    port_inner_diameter=0.03037,
    port_outer_diameter=0.04513,
    port_angular_width=20.0,
)
WAGON_WHEEL_PORT_COUNT = 6
MULTI_PORT_DIAMETER = 0.01513
ROD_OUTER_DIAMETER = 0.01937
TUBE_INNER_DIAMETER = 0.04071

COARSE_GRID = 101
MEDIUM_GRID = 401
FINE_GRID = 801
# nodes nearer the wall than this may take either sign
SIGN_MARGIN_IN_NODE_SPACINGS = 3.0
# scikit-fmm moves the zero level by up to a fifth of a node spacing when it
# initializes the distance near the wall, which leaves a bias of about 0.02 %
REGRESSION_MAP_PERIMETER_TOLERANCE = 5e-4
# measured: the slot ends on the casing within 0.08 mm on every grid
SLOT_PERIMETER_TOLERANCE = 1e-3
FINE_GRID_PERIMETER_TOLERANCE = 5e-3
MEDIUM_GRID_TOLERANCE = 1e-2
STAR_MEDIUM_GRID_TOLERANCE = 2e-2
CIRCLE_AREA_TOLERANCE = 1e-4
# marching squares on a linear field is second order
INITIAL_BURNING_SURFACE_ORDER = 2.0
INITIAL_BURNING_SURFACE_ORDER_TOLERANCE = 0.2


def _build_circle(grid_resolution, port_diameter=CIRCLE_DIAMETER, **overrides):
    return grain_geometries.MultiPortGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        port_diameter=port_diameter,
        port_radial_count=1,
        port_level_count=1,
        grid_resolution=grid_resolution,
        **overrides,
    )


def _build_slot(grid_resolution, slot_offset=SLOT_OFFSET, **overrides):
    return grain_geometries.DGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        slot_offset=slot_offset,
        grid_resolution=grid_resolution,
        **overrides,
    )


def _build_star(grid_resolution):
    return grain_geometries.StarGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        number_of_points=STAR_POINT_COUNT,
        point_length=STAR_POINT_LENGTH,
        point_width=STAR_POINT_WIDTH,
        grid_resolution=grid_resolution,
    )


def _build_wagon_wheel(grid_resolution, number_of_ports=WAGON_WHEEL_PORT_COUNT):
    return grain_geometries.WagonWheelGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        number_of_ports=number_of_ports,
        grid_resolution=grid_resolution,
        **WAGON_WHEEL,
    )


def _build_multi_port(grid_resolution):
    return grain_geometries.MultiPortGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        port_diameter=MULTI_PORT_DIAMETER,
        port_radial_count=3,
        port_level_count=2,
        grid_resolution=grid_resolution,
    )


def _build_rod_and_tube(grid_resolution, **overrides):
    return grain_geometries.RodAndTubeGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        rod_outer_diameter=ROD_OUTER_DIAMETER,
        tube_inner_diameter=TUBE_INNER_DIAMETER,
        grid_resolution=grid_resolution,
        **overrides,
    )


def _get_chord(slot_offset):
    return 2 * math.sqrt(OUTER_RADIUS**2 - slot_offset**2)


def _get_star_perimeter():
    """Each triangle side runs from its tip to where the next triangle covers it."""
    tip = np.array([0.0, -STAR_POINT_LENGTH])
    corner = np.array([0.5 * STAR_POINT_WIDTH, 0.0])
    angle = 2 * math.pi / STAR_POINT_COUNT
    next_tip = STAR_POINT_LENGTH * np.array([math.sin(angle), -math.cos(angle)])
    next_corner = -0.5 * STAR_POINT_WIDTH * np.array([math.cos(angle), math.sin(angle)])
    side = corner - tip
    fraction, _ = np.linalg.solve(
        np.column_stack([side, -(next_corner - next_tip)]), next_tip - tip
    )
    return 2 * STAR_POINT_COUNT * fraction * float(np.hypot(*side))


def _get_wagon_wheel_perimeter():
    core_radius = 0.5 * WAGON_WHEEL["core_diameter"]
    inner_radius = 0.5 * WAGON_WHEEL["port_inner_diameter"]
    outer_radius = 0.5 * WAGON_WHEEL["port_outer_diameter"]
    port_angle = math.radians(WAGON_WHEEL["port_angular_width"])
    spoke_port = (inner_radius + outer_radius) * port_angle + 2 * (
        outer_radius - inner_radius
    )
    return 2 * math.pi * core_radius + WAGON_WHEEL_PORT_COUNT * spoke_port


def _get_relative_error(measured, exact):
    return abs(measured - exact) / exact


def _get_star_reference_port(map_x, map_y, segment):
    radius = np.hypot(map_x, map_y)
    point_length = segment.normalize(STAR_POINT_LENGTH)
    point_width = segment.normalize(STAR_POINT_WIDTH)
    port = np.zeros_like(map_x, dtype=bool)
    for i in range(STAR_POINT_COUNT):
        theta = 2 * np.pi / STAR_POINT_COUNT * i
        across = abs(np.cos(theta) * map_x + np.sin(theta) * map_y)
        along = np.sin(theta) * map_x - np.cos(theta) * map_y
        port |= (across < point_width / 2 * (1 - radius / point_length)) & (
            along > -0.025
        )
    return port


def _get_wagon_wheel_reference_port(map_x, map_y, segment):
    radius = np.hypot(map_x, map_y)
    port = radius < segment.normalize(WAGON_WHEEL["core_diameter"]) / 2
    port_count = segment.number_of_ports
    half_width = np.deg2rad(WAGON_WHEEL["port_angular_width"] / 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        absolute_angle = np.abs(np.arctan(map_y / map_x))
    for port_index in range(port_count):
        displacement = 2 * np.pi / port_count * port_index
        port |= (
            (radius < segment.normalize(WAGON_WHEEL["port_outer_diameter"]) / 2)
            & (radius > segment.normalize(WAGON_WHEEL["port_inner_diameter"]) / 2)
            & (absolute_angle < displacement + half_width)
            & (absolute_angle > displacement - half_width)
        )
    return port


def _get_multi_port_reference_port(map_x, map_y, segment):
    port = np.zeros_like(map_x, dtype=bool)
    for radial_index in range(3):
        angle = 2 * np.pi * radial_index / 3
        for level in range(2):
            center = level / 2 * np.array([np.cos(angle), np.sin(angle)])
            port |= np.hypot(map_x - center[0], map_y - center[1]) < (
                segment.normalize(MULTI_PORT_DIAMETER) / 2
            )
    return port


def _get_slot_reference_port(map_x, map_y, segment):
    return map_x > segment.normalize(SLOT_OFFSET)


def _get_rod_and_tube_reference_port(map_x, map_y, segment):
    radius = np.hypot(map_x, map_y)
    return (radius > segment.normalize(ROD_OUTER_DIAMETER) / 2) & (
        radius < segment.normalize(TUBE_INNER_DIAMETER) / 2
    )


@pytest.mark.parametrize("grid_resolution", [200, 201])
@pytest.mark.parametrize(
    ("build", "reference_port"),
    [
        (_build_star, _get_star_reference_port),
        (_build_wagon_wheel, _get_wagon_wheel_reference_port),
        (
            functools.partial(_build_wagon_wheel, number_of_ports=4),
            _get_wagon_wheel_reference_port,
        ),
        (_build_multi_port, _get_multi_port_reference_port),
        (_build_slot, _get_slot_reference_port),
        (_build_rod_and_tube, _get_rod_and_tube_reference_port),
    ],
)
def test_port_sign_agrees_with_cell_inequalities_away_from_the_wall(
    build, reference_port, grid_resolution
):
    segment = build(grid_resolution)
    map_x, map_y = segment.get_coordinate_grids()
    is_port = reference_port(map_x, map_y, segment)
    nodes_to_wall = np.minimum(
        distance_transform_edt(is_port), distance_transform_edt(~is_port)
    )
    away_from_wall = nodes_to_wall > SIGN_MARGIN_IN_NODE_SPACINGS

    port_wall_distance = segment.get_port_wall_distance()

    assert np.array_equal(
        port_wall_distance[away_from_wall] < 0, is_port[away_from_wall]
    )


@pytest.mark.parametrize("grid_resolution", [COARSE_GRID, MEDIUM_GRID, FINE_GRID])
@pytest.mark.parametrize(
    ("build", "exact_perimeter", "tolerance"),
    [
        (_build_circle, math.pi * CIRCLE_DIAMETER, REGRESSION_MAP_PERIMETER_TOLERANCE),
        (_build_slot, _get_chord(SLOT_OFFSET), SLOT_PERIMETER_TOLERANCE),
    ],
)
def test_circle_and_slot_ignition_perimeters_hold_on_every_grid(
    build, exact_perimeter, tolerance, grid_resolution
):
    perimeter = build(grid_resolution).get_core_perimeter(0.0)

    assert _get_relative_error(perimeter, exact_perimeter) < tolerance


@pytest.mark.parametrize(
    ("build", "exact_perimeter"),
    [
        (_build_circle, math.pi * CIRCLE_DIAMETER),
        (_build_slot, _get_chord(SLOT_OFFSET)),
    ],
)
def test_circle_and_slot_ignition_perimeters_approach_the_exact_value(
    build, exact_perimeter
):
    coarse_error = _get_relative_error(
        build(COARSE_GRID).get_core_perimeter(0.0), exact_perimeter
    )
    fine_error = _get_relative_error(
        build(FINE_GRID).get_core_perimeter(0.0), exact_perimeter
    )

    assert fine_error < coarse_error
    assert fine_error < FINE_GRID_PERIMETER_TOLERANCE


def test_initial_burning_surface_of_a_circle_converges_at_second_order():
    exact_perimeter = math.pi * CIRCLE_DIAMETER
    grid_resolutions = [101, 201, 401]
    errors = []
    for grid_resolution in grid_resolutions:
        segment = _build_circle(grid_resolution)
        surface = np.ma.getdata(segment.get_initial_burning_surface())
        contour_length = sum(
            fmm_contours.get_length(contour)
            for contour in fmm_contours.get_iso_contours(surface, 0.0)
        )
        errors.append(
            _get_relative_error(
                segment.cells_to_meters(contour_length), exact_perimeter
            )
        )

    observed_orders = np.log2(np.asarray(errors[:-1]) / np.asarray(errors[1:]))

    assert observed_orders == pytest.approx(
        INITIAL_BURNING_SURFACE_ORDER, abs=INITIAL_BURNING_SURFACE_ORDER_TOLERANCE
    )


def test_exposed_outer_surface_adds_the_exact_casing_perimeter():
    segment = _build_circle(
        FINE_GRID,
        inhibited_surfaces=grain_models.InhibitedSurfaces(outer_surface=False),
    )

    assert (
        _get_relative_error(
            segment.get_core_perimeter(0.0),
            math.pi * (CIRCLE_DIAMETER + OUTER_DIAMETER),
        )
        < FINE_GRID_PERIMETER_TOLERANCE
    )


@pytest.mark.parametrize(
    ("build", "exact_perimeter", "tolerance"),
    [
        (_build_wagon_wheel, _get_wagon_wheel_perimeter(), MEDIUM_GRID_TOLERANCE),
        (_build_multi_port, 4 * math.pi * MULTI_PORT_DIAMETER, MEDIUM_GRID_TOLERANCE),
        (_build_slot, _get_chord(SLOT_OFFSET), MEDIUM_GRID_TOLERANCE),
        (
            _build_rod_and_tube,
            math.pi * (ROD_OUTER_DIAMETER + TUBE_INNER_DIAMETER),
            MEDIUM_GRID_TOLERANCE,
        ),
        (_build_star, _get_star_perimeter(), STAR_MEDIUM_GRID_TOLERANCE),
    ],
)
def test_ignition_perimeter_on_the_medium_grid(build, exact_perimeter, tolerance):
    perimeter = build(MEDIUM_GRID).get_core_perimeter(0.0)

    assert _get_relative_error(perimeter, exact_perimeter) < tolerance


def test_initial_port_area_of_a_circle():
    area = _build_circle(MEDIUM_GRID).get_initial_port_area()

    assert _get_relative_error(area, math.pi * (0.5 * CIRCLE_DIAMETER) ** 2) < (
        CIRCLE_AREA_TOLERANCE
    )


def test_initial_port_area_excludes_the_rod_of_a_rod_and_tube():
    area = _build_rod_and_tube(MEDIUM_GRID).get_initial_port_area()

    exact_area = 0.25 * math.pi * (TUBE_INNER_DIAMETER**2 - ROD_OUTER_DIAMETER**2)
    assert _get_relative_error(area, exact_area) < CIRCLE_AREA_TOLERANCE


def test_slot_near_the_casing_is_clipped_at_the_casing():
    slot_offset = 0.9 * OUTER_RADIUS
    segment = _build_slot(MEDIUM_GRID, slot_offset=slot_offset)
    map_x, map_y = segment.get_coordinate_grids()
    beyond_casing = np.hypot(map_x, map_y) > 1.0
    circular_segment_area = OUTER_RADIUS**2 * math.acos(
        slot_offset / OUTER_RADIUS
    ) - slot_offset * math.sqrt(OUTER_RADIUS**2 - slot_offset**2)

    assert np.all(
        np.ma.getdata(segment.get_initial_burning_surface())[beyond_casing] > 0
    )
    assert (
        _get_relative_error(segment.get_initial_port_area(), circular_segment_area)
        < MEDIUM_GRID_TOLERANCE
    )
    assert (
        _get_relative_error(segment.get_core_perimeter(0.0), _get_chord(slot_offset))
        < MEDIUM_GRID_TOLERANCE
    )


@pytest.mark.parametrize(
    ("build", "wall_on_nodes", "wall_between_nodes", "exact"),
    [
        (
            lambda size: _build_circle(201, port_diameter=size),
            0.03,
            0.03 + 0.37 * OUTER_DIAMETER / 200,
            lambda size: math.pi * size,
        ),
        (
            lambda size: _build_slot(201, slot_offset=size),
            0.01,
            0.01 + 0.37 * OUTER_DIAMETER / 200,
            _get_chord,
        ),
    ],
)
def test_wall_on_nodes_matches_a_wall_between_nodes(
    build, wall_on_nodes, wall_between_nodes, exact
):
    on_nodes_error = _get_relative_error(
        build(wall_on_nodes).get_core_perimeter(0.0), exact(wall_on_nodes)
    )
    between_nodes_error = _get_relative_error(
        build(wall_between_nodes).get_core_perimeter(0.0), exact(wall_between_nodes)
    )

    assert on_nodes_error < SLOT_PERIMETER_TOLERANCE
    assert between_nodes_error < SLOT_PERIMETER_TOLERANCE


@pytest.mark.parametrize("port_diameter", [0.03, 0.03 + 0.37 * OUTER_DIAMETER / 200])
def test_inhibited_port_does_not_burn_with_the_wall_on_or_between_nodes(
    port_diameter,
):
    segment = _build_circle(
        201,
        port_diameter=port_diameter,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            inner_surface=True, outer_surface=False
        ),
    )

    assert segment.get_web_thickness() == pytest.approx(
        OUTER_RADIUS - port_diameter / 2, abs=segment.get_radial_grid_spacing()
    )


def test_rod_enclosed_by_an_inhibited_port_stays_masked():
    segment = _build_rod_and_tube(
        201,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            inner_surface=True, outer_surface=False
        ),
    )
    map_x, map_y = segment.get_coordinate_grids()
    rod = np.hypot(map_x, map_y) < segment.normalize(ROD_OUTER_DIAMETER) / 2

    regression_map = segment.get_regression_map()

    assert np.all(np.ma.getmaskarray(regression_map)[rod])
    assert segment.get_web_thickness() == pytest.approx(
        OUTER_RADIUS - TUBE_INNER_DIAMETER / 2,
        abs=segment.get_radial_grid_spacing(),
    )

"""2D face area and burn area tables come from one pass over evenly spaced web levels.

Exact port areas are closed form for the port shapes. Diameters and offsets fall
between the nodes of every grid used here.
"""

import math

import numpy as np
import pytest

import machwave.core.geometric as geometric
import machwave.core.signed_distance as signed_distance
import machwave.models.grain.fmm as fmm
import machwave.models.grain.fmm._2d as fmm_2d
import machwave.models.grain.geometries as grain_geometries

LENGTH = 0.2
OUTER_DIAMETER = 0.1
OUTER_RADIUS = 0.5 * OUTER_DIAMETER
CIRCLE_DIAMETER = 0.03071
SLOT_OFFSET = 0.01937
STAR_POINT_COUNT = 5
STAR_POINT_LENGTH = 0.035
STAR_POINT_WIDTH = 0.012
WAGON_WHEEL_CORE_DIAMETER = 0.02071
WAGON_WHEEL_PORT_COUNT = 6
WAGON_WHEEL_PORT_INNER_DIAMETER = 0.03037
WAGON_WHEEL_PORT_OUTER_DIAMETER = 0.04513
WAGON_WHEEL_PORT_ANGULAR_WIDTH = 20.0
MULTI_PORT_DIAMETER = 0.01513
MULTI_PORT_COUNT = 4
ROD_OUTER_DIAMETER = 0.01937
TUBE_INNER_DIAMETER = 0.04071
PSEUDO_FINOCYL_CORE_DIAMETER = 0.03071
PSEUDO_FINOCYL_SLOT_COUNT = 6
PSEUDO_FINOCYL_SLOT_WIDTH = 0.00613
PSEUDO_FINOCYL_SLOT_LENGTH = 0.01937

COARSE_GRID = 101
MEDIUM_GRID = 201
FINE_GRID = 401
# measured: at most 0.004 % on the fine grid, from the port area of the initial
# burning surface
PROPELLANT_VOLUME_TOLERANCE = 1e-4
# measured: at most 0.22 % on the fine grid, from the trapezoidal sum of the
# perimeter over the web
FACE_AREA_LEFT_TOLERANCE = 5e-3
# measured: at most 0.32 % of the mean burn area on the fine grid, from linear
# interpolation between web levels where ports merge or reach the casing
BURN_AREA_ROOT_MEAN_SQUARE_TOLERANCE = 5e-3
BURN_AREA_SAMPLE_COUNT = 97
ROUND_OFF_TOLERANCE = 1e-9


class _PseudoFinocylSegment(fmm.FMMGrainSegment2D):
    """Circular core with rectangular slots, the 2D pseudo-finocyl study shape."""

    def get_port_wall_distance(self) -> np.typing.NDArray[np.float64]:
        map_x, map_y = self.get_coordinate_grids()
        core_radius = 0.5 * self.normalize(PSEUDO_FINOCYL_CORE_DIAMETER)
        slot_half_width = 0.5 * self.normalize(PSEUDO_FINOCYL_SLOT_WIDTH)
        slot_tip = core_radius + self.normalize(PSEUDO_FINOCYL_SLOT_LENGTH)
        slots = []
        for slot_index in range(PSEUDO_FINOCYL_SLOT_COUNT):
            angle = 2 * math.pi / PSEUDO_FINOCYL_SLOT_COUNT * slot_index
            along = np.array([math.sin(angle), -math.cos(angle)])
            across = np.array([math.cos(angle), math.sin(angle)])
            slots.append(
                signed_distance.get_polygon(
                    map_x,
                    map_y,
                    [
                        -slot_half_width * across,
                        slot_tip * along - slot_half_width * across,
                        slot_tip * along + slot_half_width * across,
                        slot_half_width * across,
                    ],
                )
            )
        core = signed_distance.get_circle(map_x, map_y, (0.0, 0.0), core_radius)
        return signed_distance.get_union(core, *slots)


def _build_circle(grid_resolution):
    return grain_geometries.MultiPortGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        port_diameter=CIRCLE_DIAMETER,
        port_radial_count=1,
        port_level_count=1,
        grid_resolution=grid_resolution,
    )


def _build_slot(grid_resolution):
    return grain_geometries.DGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        slot_offset=SLOT_OFFSET,
        grid_resolution=grid_resolution,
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


def _build_wagon_wheel(grid_resolution):
    return grain_geometries.WagonWheelGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        core_diameter=WAGON_WHEEL_CORE_DIAMETER,
        number_of_ports=WAGON_WHEEL_PORT_COUNT,
        port_inner_diameter=WAGON_WHEEL_PORT_INNER_DIAMETER,
        port_outer_diameter=WAGON_WHEEL_PORT_OUTER_DIAMETER,
        port_angular_width=WAGON_WHEEL_PORT_ANGULAR_WIDTH,
        grid_resolution=grid_resolution,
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


def _build_rod_and_tube(grid_resolution):
    return grain_geometries.RodAndTubeGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        rod_outer_diameter=ROD_OUTER_DIAMETER,
        tube_inner_diameter=TUBE_INNER_DIAMETER,
        grid_resolution=grid_resolution,
    )


def _build_pseudo_finocyl(grid_resolution):
    return _PseudoFinocylSegment(
        length=LENGTH, outer_diameter=OUTER_DIAMETER, grid_resolution=grid_resolution
    )


def _get_slot_port_area():
    return OUTER_RADIUS**2 * math.acos(
        SLOT_OFFSET / OUTER_RADIUS
    ) - SLOT_OFFSET * math.sqrt(OUTER_RADIUS**2 - SLOT_OFFSET**2)


def _get_star_port_area():
    """Shoelace area of the outline through each tip and each pair of crossing sides."""
    angle = 2 * math.pi / STAR_POINT_COUNT
    tip = np.array([0.0, -STAR_POINT_LENGTH])
    corner = np.array([0.5 * STAR_POINT_WIDTH, 0.0])
    next_tip = STAR_POINT_LENGTH * np.array([math.sin(angle), -math.cos(angle)])
    next_corner = -0.5 * STAR_POINT_WIDTH * np.array([math.cos(angle), math.sin(angle)])
    side = corner - tip
    fraction, _ = np.linalg.solve(
        np.column_stack([side, -(next_corner - next_tip)]), next_tip - tip
    )
    crossing = tip + fraction * side
    rotation = np.array(
        [[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]]
    )
    outline = []
    for _ in range(STAR_POINT_COUNT):
        outline.extend([tip, crossing])
        tip, crossing = rotation @ tip, rotation @ crossing
    return abs(geometric.get_polygon_signed_area(np.array(outline)))


def _get_wagon_wheel_port_area():
    sector_area = (
        0.5
        * math.radians(WAGON_WHEEL_PORT_ANGULAR_WIDTH)
        * (
            (0.5 * WAGON_WHEEL_PORT_OUTER_DIAMETER) ** 2
            - (0.5 * WAGON_WHEEL_PORT_INNER_DIAMETER) ** 2
        )
    )
    return (
        geometric.get_circle_area(WAGON_WHEEL_CORE_DIAMETER)
        + WAGON_WHEEL_PORT_COUNT * sector_area
    )


GEOMETRIES_WITH_EXACT_PORT_AREA = [
    pytest.param(
        _build_circle, geometric.get_circle_area(CIRCLE_DIAMETER), id="circle"
    ),
    pytest.param(_build_slot, _get_slot_port_area(), id="slot"),
    pytest.param(_build_star, _get_star_port_area(), id="star"),
    pytest.param(_build_wagon_wheel, _get_wagon_wheel_port_area(), id="wagon-wheel"),
    pytest.param(
        _build_multi_port,
        MULTI_PORT_COUNT * geometric.get_circle_area(MULTI_PORT_DIAMETER),
        id="multi-port",
    ),
    pytest.param(
        _build_rod_and_tube,
        geometric.get_circle_area(TUBE_INNER_DIAMETER)
        - geometric.get_circle_area(ROD_OUTER_DIAMETER),
        id="rod-and-tube",
    ),
]
GEOMETRY_BUILDERS = [
    pytest.param(_build_circle, id="circle"),
    pytest.param(_build_slot, id="slot"),
    pytest.param(_build_star, id="star"),
    pytest.param(_build_wagon_wheel, id="wagon-wheel"),
    pytest.param(_build_multi_port, id="multi-port"),
    pytest.param(_build_rod_and_tube, id="rod-and-tube"),
    pytest.param(_build_pseudo_finocyl, id="2d-pseudo-finocyl"),
]


def _get_web_distances(segment):
    return np.linspace(0.0, segment.get_web_thickness(), fmm_2d.WEB_LEVEL_COUNT)


def _get_traced_burn_area(segment, web_distance):
    return segment.get_core_perimeter(web_distance) * segment.get_length(
        web_distance
    ) + segment.exposed_end_count * segment.get_face_area(web_distance)


@pytest.mark.parametrize("build", GEOMETRY_BUILDERS)
def test_face_area_at_ignition_is_the_casing_minus_the_initial_port_area(build):
    segment = build(MEDIUM_GRID)

    assert segment.get_face_area(0.0) == pytest.approx(
        geometric.get_circle_area(OUTER_DIAMETER) - segment.get_initial_port_area(),
        rel=ROUND_OFF_TOLERANCE,
    )


@pytest.mark.parametrize(("build", "exact_port_area"), GEOMETRIES_WITH_EXACT_PORT_AREA)
def test_initial_propellant_volume_matches_the_exact_value(build, exact_port_area):
    exact_volume = (
        geometric.get_circle_area(OUTER_DIAMETER) - exact_port_area
    ) * LENGTH

    assert build(FINE_GRID).get_volume(0.0) == pytest.approx(
        exact_volume, rel=PROPELLANT_VOLUME_TOLERANCE
    )


@pytest.mark.parametrize("build", GEOMETRY_BUILDERS)
def test_face_area_left_at_the_web_thickness_is_small(build):
    segment = build(FINE_GRID)
    face_area_table = segment.get_face_area_interpolator()
    web_thickness = segment.normalize(segment.get_web_thickness())

    assert abs(face_area_table(web_thickness)) < FACE_AREA_LEFT_TOLERANCE * abs(
        face_area_table(0.0)
    )


@pytest.mark.parametrize("grid_resolution", [COARSE_GRID, MEDIUM_GRID])
def test_web_level_count_does_not_depend_on_the_grid(grid_resolution):
    segment = _build_star(grid_resolution)

    assert len(segment.get_face_area_interpolator().x) == fmm_2d.WEB_LEVEL_COUNT
    assert len(segment.get_burn_area_interpolator().x) == fmm_2d.WEB_LEVEL_COUNT


@pytest.mark.parametrize("build", GEOMETRY_BUILDERS)
def test_burn_area_between_web_levels_follows_the_traced_contour(build):
    segment = build(FINE_GRID)
    web_distances = np.linspace(
        0.0, segment.get_web_thickness(), BURN_AREA_SAMPLE_COUNT
    )[1:-1]
    table = np.array(
        [segment.get_burn_area(float(web_distance)) for web_distance in web_distances]
    )
    traced = np.array(
        [
            _get_traced_burn_area(segment, float(web_distance))
            for web_distance in web_distances
        ]
    )

    root_mean_square_difference = np.sqrt(np.mean((table - traced) ** 2))

    assert root_mean_square_difference < (
        BURN_AREA_ROOT_MEAN_SQUARE_TOLERANCE * np.mean(traced)
    )


def test_pseudo_finocyl_burn_area_at_each_web_level_is_the_traced_contour():
    segment = _build_pseudo_finocyl(MEDIUM_GRID)
    web_distances = _get_web_distances(segment)

    table = [
        segment.get_burn_area(float(web_distance)) for web_distance in web_distances
    ]
    traced = [
        _get_traced_burn_area(segment, float(web_distance))
        for web_distance in web_distances
    ]

    assert table == pytest.approx(traced, rel=ROUND_OFF_TOLERANCE)

"""The 2D burn area and face area come from one table over evenly spaced web levels.

Propellant volumes are checked against closed-form port areas.
"""

import math

import numpy as np
import pytest

import machwave.core.conversions as conversions
import machwave.core.geometric as geometric
import machwave.models.grain as grain_models
import machwave.models.grain.fmm as grain_fmm
from tests.factories import (
    DGrainSegmentFactory,
    MultiPortGrainSegmentFactory,
    RodAndTubeGrainSegmentFactory,
    StarGrainSegmentFactory,
    WagonWheelGrainSegmentFactory,
)

LENGTH = 1.0
OUTER_DIAMETER = 0.1
OUTER_RADIUS = OUTER_DIAMETER / 2
STAR_POINTS = 7
STAR_POINT_LENGTH = 0.035
STAR_POINT_WIDTH = 0.01
D_GRAIN_SLOT_OFFSET = 0.02
WAGON_WHEEL_CORE_DIAMETER = 0.02
WAGON_WHEEL_PORTS = 4
WAGON_WHEEL_PORT_INNER_DIAMETER = 0.03
WAGON_WHEEL_PORT_OUTER_DIAMETER = 0.06
WAGON_WHEEL_PORT_ANGULAR_WIDTH = 30.0
ROD_OUTER_DIAMETER = 0.01
TUBE_INNER_DIAMETER = 0.03
MULTI_PORT_DIAMETER = 0.015
MULTI_PORT_RADIAL_COUNT = 3
MULTI_PORT_LEVEL_COUNT = 2

GRID_RESOLUTION = 400
COARSE_GRID_RESOLUTION = 200
SAMPLED_WEB_COUNT = 200
RANDOM_SEED = 2026
DEFAULT_WEB_RESOLUTION = 400
SMALL_WEB_RESOLUTION = 50
ROUND_OFF_TOLERANCE = 1e-12
# measured at 400 nodes: under 0.004% on every geometry
PROPELLANT_VOLUME_TOLERANCE = 1e-4
# measured at 400 nodes: star 0.32%, multi-port 0.20%, wagon wheel 0.18%
FACE_AREA_LEFT_TOLERANCE = 0.005
# root mean square over the burn, measured at 400 nodes: wagon wheel 0.26%, star
# 0.05%, D grain 0.003%
BURN_AREA_TOLERANCE = 0.005


def _build_star(**overrides):
    return StarGrainSegmentFactory.build(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        number_of_points=STAR_POINTS,
        point_length=STAR_POINT_LENGTH,
        point_width=STAR_POINT_WIDTH,
        **overrides,
    )


def _build_d_grain(**overrides):
    return DGrainSegmentFactory.build(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        slot_offset=D_GRAIN_SLOT_OFFSET,
        **overrides,
    )


def _build_wagon_wheel(**overrides):
    return WagonWheelGrainSegmentFactory.build(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        core_diameter=WAGON_WHEEL_CORE_DIAMETER,
        number_of_ports=WAGON_WHEEL_PORTS,
        port_inner_diameter=WAGON_WHEEL_PORT_INNER_DIAMETER,
        port_outer_diameter=WAGON_WHEEL_PORT_OUTER_DIAMETER,
        port_angular_width=WAGON_WHEEL_PORT_ANGULAR_WIDTH,
        **overrides,
    )


def _build_rod_and_tube(**overrides):
    return RodAndTubeGrainSegmentFactory.build(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        rod_outer_diameter=ROD_OUTER_DIAMETER,
        tube_inner_diameter=TUBE_INNER_DIAMETER,
        **overrides,
    )


def _build_multi_port(**overrides):
    return MultiPortGrainSegmentFactory.build(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        port_diameter=MULTI_PORT_DIAMETER,
        port_radial_count=MULTI_PORT_RADIAL_COUNT,
        port_level_count=MULTI_PORT_LEVEL_COUNT,
        **overrides,
    )


def _get_star_port_area():
    """Triangles from the center to each tip and inner vertex, 2N times."""
    half_angle = math.pi / STAR_POINTS
    half_width = STAR_POINT_WIDTH / 2
    inner_vertex_radius = half_width / (
        math.sin(half_angle) + half_width / STAR_POINT_LENGTH * math.cos(half_angle)
    )
    return STAR_POINTS * STAR_POINT_LENGTH * inner_vertex_radius * math.sin(half_angle)


def _get_d_grain_port_area():
    return OUTER_RADIUS**2 * math.acos(
        D_GRAIN_SLOT_OFFSET / OUTER_RADIUS
    ) - D_GRAIN_SLOT_OFFSET * math.sqrt(OUTER_RADIUS**2 - D_GRAIN_SLOT_OFFSET**2)


def _get_wagon_wheel_port_area():
    angular_width = conversions.convert_degrees_to_radians(
        WAGON_WHEEL_PORT_ANGULAR_WIDTH
    )
    port_area = (
        angular_width
        / 2
        * (
            (WAGON_WHEEL_PORT_OUTER_DIAMETER / 2) ** 2
            - (WAGON_WHEEL_PORT_INNER_DIAMETER / 2) ** 2
        )
    )
    return (
        geometric.get_circle_area(WAGON_WHEEL_CORE_DIAMETER)
        + WAGON_WHEEL_PORTS * port_area
    )


def _get_rod_and_tube_port_area():
    return geometric.get_circle_area(TUBE_INNER_DIAMETER) - geometric.get_circle_area(
        ROD_OUTER_DIAMETER
    )


def _get_multi_port_port_area():
    distinct_ports = 1 + MULTI_PORT_RADIAL_COUNT * (MULTI_PORT_LEVEL_COUNT - 1)
    return distinct_ports * geometric.get_circle_area(MULTI_PORT_DIAMETER)


all_2d_geometries = pytest.mark.parametrize(
    "build",
    [
        _build_star,
        _build_d_grain,
        _build_wagon_wheel,
        _build_rod_and_tube,
        _build_multi_port,
    ],
)
table_error_geometries = pytest.mark.parametrize(
    "build", [_build_star, _build_d_grain, _build_wagon_wheel]
)


@all_2d_geometries
def test_face_area_at_ignition_is_the_casing_minus_the_initial_port(build):
    segment = build(grid_resolution=GRID_RESOLUTION)

    assert segment.get_face_area(0.0) == pytest.approx(
        geometric.get_circle_area(OUTER_DIAMETER) - segment.get_initial_port_area(),
        rel=ROUND_OFF_TOLERANCE,
    )


@pytest.mark.parametrize(
    ("build", "exact_port_area"),
    [
        (_build_star, _get_star_port_area()),
        (_build_d_grain, _get_d_grain_port_area()),
        (_build_wagon_wheel, _get_wagon_wheel_port_area()),
        (_build_rod_and_tube, _get_rod_and_tube_port_area()),
        (_build_multi_port, _get_multi_port_port_area()),
    ],
)
def test_propellant_volume_matches_the_exact_one(build, exact_port_area):
    segment = build(grid_resolution=GRID_RESOLUTION)
    exact_volume = (
        geometric.get_circle_area(OUTER_DIAMETER) - exact_port_area
    ) * LENGTH

    assert segment.get_volume(0.0) == pytest.approx(
        exact_volume, rel=PROPELLANT_VOLUME_TOLERANCE
    )


@all_2d_geometries
def test_face_area_left_at_the_web_thickness_is_small(build):
    segment = build(grid_resolution=GRID_RESOLUTION)
    face_area_table = segment.get_face_area_interpolator()
    web_levels = face_area_table.x  # type: ignore[attr-defined]

    face_area_left = abs(float(face_area_table(web_levels[-1])))
    assert face_area_left < FACE_AREA_LEFT_TOLERANCE * float(
        face_area_table(web_levels[0])
    )


@pytest.mark.parametrize("grid_resolution", [COARSE_GRID_RESOLUTION, GRID_RESOLUTION])
def test_table_has_the_default_web_resolution_at_any_grid_resolution(
    grid_resolution,
):
    segment = _build_d_grain(grid_resolution=grid_resolution)

    assert (
        segment.web_resolution
        == grain_fmm.DEFAULT_WEB_RESOLUTION_2D
        == DEFAULT_WEB_RESOLUTION
    )
    assert len(segment.get_burn_area_interpolator().x) == DEFAULT_WEB_RESOLUTION  # type: ignore[attr-defined]
    assert len(segment.get_face_area_interpolator().x) == DEFAULT_WEB_RESOLUTION  # type: ignore[attr-defined]


def test_web_levels_span_zero_to_the_web_thickness():
    segment = _build_d_grain(
        grid_resolution=COARSE_GRID_RESOLUTION, web_resolution=SMALL_WEB_RESOLUTION
    )
    web_levels = segment.get_burn_area_interpolator().x  # type: ignore[attr-defined]

    assert len(web_levels) == SMALL_WEB_RESOLUTION
    assert web_levels[0] == 0.0
    assert segment.denormalize(web_levels[-1]) == pytest.approx(
        segment.get_web_thickness(), rel=ROUND_OFF_TOLERANCE
    )


@all_2d_geometries
def test_web_resolution_is_forwarded_to_the_segment(build):
    assert build(web_resolution=SMALL_WEB_RESOLUTION).web_resolution == (
        SMALL_WEB_RESOLUTION
    )


def test_web_resolution_below_one_is_rejected():
    with pytest.raises(
        grain_models.GrainGeometryError,
        match="Web resolution must be at least 1, got 0",
    ):
        _build_d_grain(web_resolution=0)


@table_error_geometries
def test_burn_area_at_a_web_level_equals_the_traced_contour(build):
    segment = build(
        grid_resolution=GRID_RESOLUTION,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            upper_end=True, lower_end=True
        ),
    )
    web_levels = segment.get_burn_area_interpolator().x  # type: ignore[attr-defined]
    web_distances = segment.denormalize(web_levels[:-1])

    np.testing.assert_allclose(
        [segment.get_burn_area(web) for web in web_distances],
        [segment.get_core_area(web) for web in web_distances],
        rtol=ROUND_OFF_TOLERANCE,
    )


@table_error_geometries
def test_burn_area_between_web_levels_follows_the_traced_contour(build):
    segment = build(
        grid_resolution=GRID_RESOLUTION,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            upper_end=True, lower_end=True
        ),
    )
    web_distances = np.random.default_rng(RANDOM_SEED).uniform(
        0.0, segment.get_web_thickness(), SAMPLED_WEB_COUNT
    )
    table_burn_areas = np.array([segment.get_burn_area(web) for web in web_distances])
    traced_burn_areas = np.array([segment.get_core_area(web) for web in web_distances])

    root_mean_square_error = np.sqrt(
        np.mean((table_burn_areas - traced_burn_areas) ** 2)
    )
    assert root_mean_square_error < BURN_AREA_TOLERANCE * np.mean(traced_burn_areas)

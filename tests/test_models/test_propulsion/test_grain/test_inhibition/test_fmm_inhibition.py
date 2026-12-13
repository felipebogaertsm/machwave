"""Tests that FMM inhibition is applied correctly for 2D and 3D grains."""

import numpy as np
import pytest

import machwave.models.grain as grain_models
import machwave.models.grain.geometries as grain_geometries

# ── shared geometry params ────────────────────────────────────────────────────

STAR_PARAMS = dict(
    length=100e-3,
    outer_diameter=50e-3,
    number_of_points=5,
    point_length=15e-3,
    point_width=8e-3,
    grid_resolution=100,
)

CONICAL_PARAMS = dict(
    length=100e-3,
    outer_diameter=50e-3,
    upper_core_diameter=15e-3,
    lower_core_diameter=10e-3,
)

TUBE_LENGTH = 80e-3
TUBE_OUTER_DIAMETER = 100e-3
TUBE_CORE_DIAMETER = 40e-3
TUBE_GRID_RESOLUTION = 101
# bore and casing burn toward each other and meet halfway
TUBE_WEB_THICKNESS = 0.25 * (TUBE_OUTER_DIAMETER - TUBE_CORE_DIAMETER)
# measured -0.04% at 101 nodes
EXPOSED_CASING_BURN_AREA_TOLERANCE = 0.01
# fast marching overshoots an exact tube web: measured 0.06 h to 0.11 h at 101-401 nodes
TUBE_WEB_THICKNESS_TOLERANCE_NODE_SPACINGS = 0.15


# ── helpers ───────────────────────────────────────────────────────────────────


def _is_outside_casing(segment):
    map_x, map_y = segment.get_coordinate_grids()[:2]
    return np.hypot(map_x, map_y) >= 1.0


def _is_in_port(segment):
    return segment.get_port_wall_distance() < 0


def _is_masked(surface):
    return np.ma.getmaskarray(surface)


def _tube_with_exposed_casing(*, upper_end, lower_end):
    return grain_geometries.ConicalGrainSegment(
        length=TUBE_LENGTH,
        outer_diameter=TUBE_OUTER_DIAMETER,
        upper_core_diameter=TUBE_CORE_DIAMETER,
        lower_core_diameter=TUBE_CORE_DIAMETER,
        grid_resolution=TUBE_GRID_RESOLUTION,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, upper_end=upper_end, lower_end=lower_end
        ),
    )


def _tube_with_exposed_casing_burn_area():
    """Bore, casing and one annular end face at ignition [m^2]."""
    lateral_area = np.pi * (TUBE_CORE_DIAMETER + TUBE_OUTER_DIAMETER) * TUBE_LENGTH
    end_face_area = 0.25 * np.pi * (TUBE_OUTER_DIAMETER**2 - TUBE_CORE_DIAMETER**2)
    return lateral_area + end_face_area


def _is_burning_end(segment, slice_index: int) -> bool:
    """
    Report whether the end face at slice `slice_index` burns.

    An exposed end face leaves its whole slice one axial step from the burning
    surface; an inhibited one regresses from the bore, like the interior.
    """
    end_slice_depth = float(segment.get_regression_map()[slice_index].max())
    axial_step = segment.normalize(segment.get_axial_grid_spacing())
    return end_slice_depth <= 1.5 * axial_step


# ── 2D: outer surface ─────────────────────────────────────────────────────────


def test_2d_outer_surface_inhibited_by_default():
    segment = grain_geometries.StarGrainSegment(**STAR_PARAMS)
    surface = segment.get_initial_burning_surface()

    assert np.all(_is_masked(surface)[_is_outside_casing(segment)])


def test_2d_outer_surface_exposed_burns_from_the_casing():
    segment = grain_geometries.StarGrainSegment(
        **STAR_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(outer_surface=False),
    )
    surface = segment.get_initial_burning_surface()
    outside = _is_outside_casing(segment)

    assert not np.any(_is_masked(surface)[outside])
    assert np.all(np.ma.getdata(surface)[outside] <= 0)
    assert np.all(np.ma.getmaskarray(segment.get_regression_map())[outside])


# ── 2D: inner surface ─────────────────────────────────────────────────────────


def test_2d_inner_surface_exposed_by_default():
    segment = grain_geometries.StarGrainSegment(**STAR_PARAMS)
    surface = segment.get_initial_burning_surface()
    port = _is_in_port(segment)

    assert not np.any(_is_masked(surface)[port])
    assert np.all(np.ma.getdata(surface)[port] < 0)


def test_2d_inner_surface_inhibited_masks_the_port():
    segment = grain_geometries.StarGrainSegment(
        **STAR_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(inner_surface=True),
    )
    surface = segment.get_initial_burning_surface()

    assert np.all(_is_masked(surface)[_is_in_port(segment)])
    assert not segment.has_cross_section_regression


# ── 2D: OD=F + ID=T interaction ──────────────────────────────────────────────


def test_2d_outer_exposed_inner_inhibited():
    segment = grain_geometries.StarGrainSegment(
        **STAR_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, inner_surface=True
        ),
    )
    surface = segment.get_initial_burning_surface()
    outside = _is_outside_casing(segment)

    assert np.all(_is_masked(surface)[_is_in_port(segment)])
    assert np.all(np.ma.getdata(surface)[outside] <= 0)
    assert segment.has_cross_section_regression


# ── 3D: end faces ─────────────────────────────────────────────────────────────


def test_3d_upper_end_exposed_by_default():
    """Default: UE=F → the upper end face burns."""
    segment = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(outer_surface=False),
    )
    assert _is_burning_end(segment, -1), "Upper end should be burning by default."


def test_3d_upper_end_inhibited():
    """UE=T → the upper end face does not burn."""
    segment = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, upper_end=True
        ),
    )
    assert not _is_burning_end(segment, -1), "Upper end inhibited but still burning."


def test_3d_lower_end_exposed_by_default():
    """Default: LE=F → the lower end face burns."""
    segment = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(outer_surface=False),
    )
    assert _is_burning_end(segment, 0), "Lower end should be burning by default."


def test_3d_lower_end_inhibited():
    """LE=T → the lower end face does not burn."""
    segment = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, lower_end=True
        ),
    )
    assert not _is_burning_end(segment, 0), "Lower end inhibited but still burning."


def test_3d_both_ends_inhibited():
    """UE=T, LE=T → neither end face burns."""
    segment = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, upper_end=True, lower_end=True
        ),
    )
    assert not _is_burning_end(segment, -1), "Upper end inhibited but still burning."
    assert not _is_burning_end(segment, 0), "Lower end inhibited but still burning."


# ── 3D: OD=F + end inhibition interaction ────────────────────────────────────


def test_3d_outer_exposed_upper_end_inhibited():
    """OD=F, UE=T → the casing burns from ignition; the upper face does not."""
    segment = _tube_with_exposed_casing(upper_end=True, lower_end=False)

    assert segment.get_burn_area(0.0) == pytest.approx(
        _tube_with_exposed_casing_burn_area(), rel=EXPOSED_CASING_BURN_AREA_TOLERANCE
    )
    assert segment.get_web_thickness() == pytest.approx(
        TUBE_WEB_THICKNESS,
        abs=TUBE_WEB_THICKNESS_TOLERANCE_NODE_SPACINGS
        * segment.get_radial_grid_spacing(),
    )
    assert not _is_burning_end(segment, -1), "UE=T: upper end should not be burning."


def test_3d_outer_exposed_lower_end_inhibited():
    """OD=F, LE=T → the casing burns from ignition; the lower face does not."""
    segment = _tube_with_exposed_casing(upper_end=False, lower_end=True)

    assert segment.get_burn_area(0.0) == pytest.approx(
        _tube_with_exposed_casing_burn_area(), rel=EXPOSED_CASING_BURN_AREA_TOLERANCE
    )
    assert segment.get_web_thickness() == pytest.approx(
        TUBE_WEB_THICKNESS,
        abs=TUBE_WEB_THICKNESS_TOLERANCE_NODE_SPACINGS
        * segment.get_radial_grid_spacing(),
    )
    assert not _is_burning_end(segment, 0), "LE=T: lower end should not be burning."

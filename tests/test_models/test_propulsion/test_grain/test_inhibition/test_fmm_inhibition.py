"""Tests that FMM inhibition is applied correctly for 2D and 3D grains."""

import numpy as np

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


# ── helpers ───────────────────────────────────────────────────────────────────


def _outside_casing(segment):
    map_x, map_y = segment.get_coordinate_grids()[:2]
    return np.hypot(map_x, map_y) >= 1.0


def _in_port(segment):
    return segment.get_port_signed_distance() < 0


def _is_masked(surface):
    return np.ma.getmaskarray(surface)


def _is_burning_end(segment, idx: int) -> bool:
    """
    Report whether the end face at slice `idx` burns.

    An exposed end face leaves its whole slice one axial step from the burning
    surface; an inhibited one regresses from the bore, like the interior.
    """
    end_slice_depth = float(segment.get_regression_map()[idx].max())
    axial_step = segment.normalize(segment.get_axial_grid_spacing())
    return end_slice_depth <= 1.5 * axial_step


# ── 2D: outer surface ─────────────────────────────────────────────────────────


def test_2d_outer_surface_inhibited_by_default():
    seg = grain_geometries.StarGrainSegment(**STAR_PARAMS)
    surface = seg.get_initial_burning_surface()

    assert np.all(_is_masked(surface)[_outside_casing(seg)])


def test_2d_outer_surface_exposed_burns_from_the_casing():
    seg = grain_geometries.StarGrainSegment(
        **STAR_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(outer_surface=False),
    )
    surface = seg.get_initial_burning_surface()
    outside = _outside_casing(seg)

    assert not np.any(_is_masked(surface)[outside])
    assert np.all(np.ma.getdata(surface)[outside] <= 0)
    assert np.all(np.ma.getmaskarray(seg.get_regression_map())[outside])


# ── 2D: inner surface ─────────────────────────────────────────────────────────


def test_2d_inner_surface_exposed_by_default():
    seg = grain_geometries.StarGrainSegment(**STAR_PARAMS)
    surface = seg.get_initial_burning_surface()
    port = _in_port(seg)

    assert not np.any(_is_masked(surface)[port])
    assert np.all(np.ma.getdata(surface)[port] < 0)


def test_2d_inner_surface_inhibited_masks_the_port():
    seg = grain_geometries.StarGrainSegment(
        **STAR_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(inner_surface=True),
    )
    surface = seg.get_initial_burning_surface()

    assert np.all(_is_masked(surface)[_in_port(seg)])
    assert not seg.has_cross_section_regression


# ── 2D: OD=F + ID=T interaction ──────────────────────────────────────────────


def test_2d_outer_exposed_inner_inhibited():
    seg = grain_geometries.StarGrainSegment(
        **STAR_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, inner_surface=True
        ),
    )
    surface = seg.get_initial_burning_surface()
    outside = _outside_casing(seg)

    assert np.all(_is_masked(surface)[_in_port(seg)])
    assert np.all(np.ma.getdata(surface)[outside] <= 0)
    assert seg.has_cross_section_regression


# ── 3D: end faces ─────────────────────────────────────────────────────────────


def test_3d_upper_end_exposed_by_default():
    """Default: UE=F → the upper end face burns."""
    seg = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(outer_surface=False),
    )
    assert _is_burning_end(seg, -1), "Upper end should be burning by default."


def test_3d_upper_end_inhibited():
    """UE=T → the upper end face does not burn."""
    seg = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, upper_end=True
        ),
    )
    assert not _is_burning_end(seg, -1), "Upper end inhibited but still burning."


def test_3d_lower_end_exposed_by_default():
    """Default: LE=F → the lower end face burns."""
    seg = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(outer_surface=False),
    )
    assert _is_burning_end(seg, 0), "Lower end should be burning by default."


def test_3d_lower_end_inhibited():
    """LE=T → the lower end face does not burn."""
    seg = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, lower_end=True
        ),
    )
    assert not _is_burning_end(seg, 0), "Lower end inhibited but still burning."


def test_3d_both_ends_inhibited():
    """UE=T, LE=T → neither end face burns."""
    seg = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, upper_end=True, lower_end=True
        ),
    )
    assert not _is_burning_end(seg, -1), "Upper end inhibited but still burning."
    assert not _is_burning_end(seg, 0), "Lower end inhibited but still burning."


# ── 3D: OD=F + end inhibition interaction ────────────────────────────────────


def test_3d_outer_exposed_upper_end_inhibited():
    """OD=F, UE=T → outer surface burns along the body; upper face does not."""
    seg = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, upper_end=True
        ),
    )
    mf = seg.get_initial_burning_surface()

    from scipy.ndimage import binary_erosion

    mid = mf.shape[0] // 2
    sl = mf[mid]
    inside = ~np.ma.getmaskarray(sl)
    boundary = inside & ~binary_erosion(inside)

    assert np.any((sl.data == 0) & boundary), (
        "OD=F: outer boundary at mid-slice should be burning."
    )
    assert not _is_burning_end(seg, -1), "UE=T: upper end should not be burning."


def test_3d_outer_exposed_lower_end_inhibited():
    """OD=F, LE=T → outer surface burns along the body; lower face does not."""
    seg = grain_geometries.ConicalGrainSegment(
        **CONICAL_PARAMS,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            outer_surface=False, lower_end=True
        ),
    )
    mf = seg.get_initial_burning_surface()

    from scipy.ndimage import binary_erosion

    mid = mf.shape[0] // 2
    sl = mf[mid]
    inside = ~np.ma.getmaskarray(sl)
    boundary = inside & ~binary_erosion(inside)

    assert np.any((sl.data == 0) & boundary), (
        "OD=F: outer boundary at mid-slice should be burning."
    )
    assert not _is_burning_end(seg, 0), "LE=T: lower end should not be burning."

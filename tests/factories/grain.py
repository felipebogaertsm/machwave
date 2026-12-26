from __future__ import annotations

from typing import Any, TypeVar

import machwave.models.grain.fmm as grain_fmm
import machwave.models.grain.geometries as grain_geometries
import machwave.models.grain.segment as grain_segment

SegmentType = TypeVar("SegmentType", bound=grain_fmm.FMMGrainSegment3D)


def _with_minimum_grid_resolution(
    segment_class: type[SegmentType], minimum_grid_resolution: int | None
) -> type[SegmentType]:
    """Return the segment class, with its grid floor lowered for convergence studies."""
    if minimum_grid_resolution is None:
        return segment_class
    return type(
        segment_class.__name__,
        (segment_class,),
        {"minimum_grid_resolution": minimum_grid_resolution},
    )


class BatesSegmentFactory:
    @classmethod
    def build(cls, **overrides: Any) -> grain_geometries.BatesSegment:
        kwargs: dict[str, Any] = dict(
            outer_diameter=0.1,
            core_diameter=0.04,
            length=0.2,
            density_ratio=1.0,
        )
        kwargs.update(overrides)
        return grain_geometries.BatesSegment(**kwargs)


class StarGrainSegmentFactory:
    @classmethod
    def build(cls, **overrides: Any) -> grain_geometries.StarGrainSegment:
        kwargs: dict[str, Any] = dict(
            length=1.0,
            outer_diameter=0.1,
            number_of_points=5,
            point_length=0.035,
            point_width=0.01,
            density_ratio=1.0,
        )
        kwargs.update(overrides)
        return grain_geometries.StarGrainSegment(**kwargs)


class WagonWheelGrainSegmentFactory:
    @classmethod
    def build(cls, **overrides: Any) -> grain_geometries.WagonWheelGrainSegment:
        kwargs: dict[str, Any] = dict(
            length=1.0,
            outer_diameter=0.1,
            core_diameter=0.02,
            number_of_ports=6,
            port_inner_diameter=0.03,
            port_outer_diameter=0.045,
            port_angular_width=0.1,
            density_ratio=1.0,
        )
        kwargs.update(overrides)
        return grain_geometries.WagonWheelGrainSegment(**kwargs)


class RodAndTubeGrainSegmentFactory:
    @classmethod
    def build(cls, **overrides: Any) -> grain_geometries.RodAndTubeGrainSegment:
        kwargs: dict[str, Any] = dict(
            length=1.0,
            outer_diameter=0.1,
            rod_outer_diameter=0.01,
            tube_inner_diameter=0.03,
            density_ratio=1.0,
        )
        kwargs.update(overrides)
        return grain_geometries.RodAndTubeGrainSegment(**kwargs)


class MultiPortGrainSegmentFactory:
    @classmethod
    def build(cls, **overrides: Any) -> grain_geometries.MultiPortGrainSegment:
        kwargs: dict[str, Any] = dict(
            length=1.0,
            outer_diameter=0.1,
            port_diameter=0.015,
            port_radial_count=3,
            port_level_count=1,
            density_ratio=1.0,
        )
        kwargs.update(overrides)
        return grain_geometries.MultiPortGrainSegment(**kwargs)


class SinglePortGrainSegmentFactory:
    """Circular port burning on the port wall alone, as in a hybrid motor."""

    @classmethod
    def build(cls, **overrides: Any) -> grain_geometries.MultiPortGrainSegment:
        kwargs: dict[str, Any] = dict(
            length=0.25,
            outer_diameter=0.06,
            port_diameter=0.025,
            port_radial_count=1,
            port_level_count=1,
            inhibited_surfaces=grain_segment.InhibitedSurfaces(
                upper_end=True, lower_end=True
            ),
        )
        kwargs.update(overrides)
        return grain_geometries.MultiPortGrainSegment(**kwargs)


class DGrainSegmentFactory:
    @classmethod
    def build(cls, **overrides: Any) -> grain_geometries.DGrainSegment:
        kwargs: dict[str, Any] = dict(
            length=1.0,
            outer_diameter=0.1,
            slot_offset=0.02,
            density_ratio=1.0,
        )
        kwargs.update(overrides)
        return grain_geometries.DGrainSegment(**kwargs)


class ConicalGrainSegmentFactory:
    @classmethod
    def build(
        cls, *, minimum_grid_resolution: int | None = None, **overrides: Any
    ) -> grain_geometries.ConicalGrainSegment:
        kwargs: dict[str, Any] = dict(
            length=1.0,
            outer_diameter=0.1,
            upper_core_diameter=0.04,
            lower_core_diameter=0.04,
            density_ratio=1.0,
        )
        kwargs.update(overrides)
        return _with_minimum_grid_resolution(
            grain_geometries.ConicalGrainSegment, minimum_grid_resolution
        )(**kwargs)


class FinocylGrainSegmentFactory:
    @classmethod
    def build(
        cls, *, minimum_grid_resolution: int | None = None, **overrides: Any
    ) -> grain_geometries.FinocylGrainSegment:
        kwargs: dict[str, Any] = dict(
            length=0.3,
            outer_diameter=0.1,
            core_diameter=0.03,
            number_of_fins=6,
            fin_length=0.02,
            fin_width=0.006,
            density_ratio=1.0,
        )
        kwargs.update(overrides)
        # Center the finned band so the default segment is axially symmetric.
        kwargs.setdefault("finned_length", kwargs["length"] / 2)
        kwargs.setdefault(
            "fin_axial_offset", (kwargs["length"] - kwargs["finned_length"]) / 2
        )
        return _with_minimum_grid_resolution(
            grain_geometries.FinocylGrainSegment, minimum_grid_resolution
        )(**kwargs)

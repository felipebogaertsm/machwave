import numpy as np

import machwave.core.signed_distance as signed_distance
import machwave.models.grain as grain
import machwave.models.grain.base as grain_base
import machwave.models.grain.fmm as grain_fmm


class ConicalGrainSegment(grain_fmm.FMMGrainSegment3D):
    """Grain segment with a conical port tapering between two diameters."""

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        upper_core_diameter: float,
        lower_core_diameter: float,
        inhibited_surfaces: grain_base.InhibitedSurfaces | None = None,
        grid_resolution: int = grain_fmm.DEFAULT_GRID_RESOLUTION_3D,
        density_ratio: float = 1.0,
        web_resolution: int = grain_fmm.DEFAULT_WEB_RESOLUTION,
    ) -> None:
        """
        Initialize a conical grain segment.

        Args:
            length: Segment length [m].
            outer_diameter: Outer diameter [m].
            upper_core_diameter: Core diameter at the upper (bulkhead) end [m].
            lower_core_diameter: Core diameter at the lower (nozzle) end [m].
            inhibited_surfaces: Surfaces inhibited from burning.
            grid_resolution: Grid points per axis of the cross-section.
            density_ratio: Ratio of real to ideal propellant density.
            web_resolution: Web levels sampled for the burn area table.
        """
        self.upper_core_diameter = upper_core_diameter
        self.lower_core_diameter = lower_core_diameter

        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=grid_resolution,
            density_ratio=density_ratio,
            web_resolution=web_resolution,
        )

    def validate(self) -> None:
        """Validate conical segment geometry."""
        super().validate()

        if not self.upper_core_diameter > 0:
            raise grain.GrainGeometryError(
                f"Upper core diameter must be positive, got {self.upper_core_diameter}"
            )
        if not self.upper_core_diameter < self.outer_diameter:
            raise grain.GrainGeometryError(
                f"Upper core diameter ({self.upper_core_diameter}) must be less than "
                f"outer diameter ({self.outer_diameter})"
            )
        if not self.lower_core_diameter > 0:
            raise grain.GrainGeometryError(
                f"Lower core diameter must be positive, got {self.lower_core_diameter}"
            )
        if not self.lower_core_diameter < self.outer_diameter:
            raise grain.GrainGeometryError(
                f"Lower core diameter ({self.lower_core_diameter}) must be less than "
                f"outer diameter ({self.outer_diameter})"
            )

    def get_port_wall_distance(self) -> np.typing.NDArray[np.float64]:
        """Return the signed distance to the conical port, a revolved trapezoid."""
        map_x, map_y, map_z = self.get_coordinate_grids()
        lower_core_radius = self.normalize(self.lower_core_diameter) / 2
        upper_core_radius = self.normalize(self.upper_core_diameter) / 2
        length = self.normalize(self.length)
        # the port runs one slice past each end face, so no end face reads as a wall
        overhang = self.normalize(self.get_axial_grid_spacing())
        radius_change_per_length = (upper_core_radius - lower_core_radius) / length

        aft_z = -overhang
        forward_z = length + overhang
        aft_radius = max(lower_core_radius - radius_change_per_length * overhang, 0.0)
        forward_radius = max(
            upper_core_radius + radius_change_per_length * overhang, 0.0
        )
        return signed_distance.get_solid_of_revolution(
            map_x,
            map_y,
            map_z,
            [
                (0.0, aft_z),
                (aft_radius, aft_z),
                (forward_radius, forward_z),
                (0.0, forward_z),
            ],
        )

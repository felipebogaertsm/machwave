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
        grid_resolution: int = grain_fmm.DEFAULT_3D_GRID_RESOLUTION,
        density_ratio: float = 1.0,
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
        """
        self.upper_core_diameter = upper_core_diameter
        self.lower_core_diameter = lower_core_diameter

        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=grid_resolution,
            density_ratio=density_ratio,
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
        """
        Return the signed distance to the conical port wall [normalized radius].

        The port is the frustum between the two core diameters, revolved from its
        meridian section. Its wall runs on past each end face by one axial slice, so
        the closing faces of the section never sit next to a node.
        """
        map_x, map_y, map_z = self.get_coordinate_grids()
        # map_z is 1 at the aft (nozzle) slice and 0 at the forward (bulkhead) slice.
        normalized_length = self.normalize(self.length)
        end_extension = self.normalize(self.get_axial_grid_spacing())
        upper_core_radius = self.normalize(0.5 * self.upper_core_diameter)
        lower_core_radius = self.normalize(0.5 * self.lower_core_diameter)
        core_radius_slope = (lower_core_radius - upper_core_radius) / normalized_length
        profile = [
            (
                max(upper_core_radius - core_radius_slope * end_extension, 0.0),
                -end_extension,
            ),
            (
                max(lower_core_radius + core_radius_slope * end_extension, 0.0),
                normalized_length + end_extension,
            ),
        ]
        return signed_distance.get_revolution(
            map_x, map_y, map_z * normalized_length, profile
        )

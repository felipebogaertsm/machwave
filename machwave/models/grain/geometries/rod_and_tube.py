import numpy as np
import numpy.typing as npt

import machwave.core.signed_distance as signed_distance
import machwave.models.grain as grain
import machwave.models.grain.fmm as grain_fmm
import machwave.models.grain.segment as grain_segment


class RodAndTubeGrainSegment(grain_fmm.FMMGrainSegment2D):
    """Rod-and-tube grain segment: central rod inside a concentric tube."""

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        rod_outer_diameter: float,
        tube_inner_diameter: float,
        inhibited_surfaces: grain_segment.InhibitedSurfaces | None = None,
        grid_resolution: int = grain_fmm.DEFAULT_GRID_RESOLUTION_2D,
        density_ratio: float = 1.0,
        web_resolution: int = grain_fmm.DEFAULT_WEB_RESOLUTION_2D,
    ) -> None:
        """
        Initialize a rod-and-tube grain segment.

        Args:
            length: Segment length [m].
            outer_diameter: Outer (tube outer) diameter [m].
            rod_outer_diameter: Central rod outer diameter [m].
            tube_inner_diameter: Tube inner diameter [m].
            inhibited_surfaces: Surfaces inhibited from burning.
            grid_resolution: Grid points per axis of the cross-section.
            density_ratio: Ratio of real to ideal propellant density.
            web_resolution: Web levels sampled for the burn area and face area tables.
        """
        self.rod_outer_diameter = rod_outer_diameter
        self.tube_inner_diameter = tube_inner_diameter

        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=grid_resolution,
            density_ratio=density_ratio,
            web_resolution=web_resolution,
        )

    def validate(self) -> None:
        """Validate rod-and-tube segment geometry."""
        super().validate()

        if not self.rod_outer_diameter > 0:
            raise grain.GrainGeometryError(
                f"Rod outer diameter must be positive, got {self.rod_outer_diameter}"
            )
        if not self.tube_inner_diameter > self.rod_outer_diameter:
            raise grain.GrainGeometryError(
                f"Tube inner diameter ({self.tube_inner_diameter}) must be greater than "
                f"rod outer diameter ({self.rod_outer_diameter})"
            )
        if not self.tube_inner_diameter < self.outer_diameter:
            raise grain.GrainGeometryError(
                f"Tube inner diameter ({self.tube_inner_diameter}) must be less than "
                f"outer diameter ({self.outer_diameter})"
            )

    def get_port_wall_distance(self) -> npt.NDArray[np.float64]:
        """Return the signed distance to the annular port between rod and tube."""
        map_x, map_y = self.get_coordinate_grids()
        outside_rod = -signed_distance.get_circle(
            map_x, map_y, (0.0, 0.0), self.normalize(self.rod_outer_diameter) / 2
        )
        inside_tube = signed_distance.get_circle(
            map_x, map_y, (0.0, 0.0), self.normalize(self.tube_inner_diameter) / 2
        )
        return signed_distance.get_intersection(outside_rod, inside_tube)

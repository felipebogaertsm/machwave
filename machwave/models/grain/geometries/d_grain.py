import numpy as np
import numpy.typing as npt

import machwave.models.grain as grain
import machwave.models.grain.fmm as grain_fmm
import machwave.models.grain.segment as grain_segment


class DGrainSegment(grain_fmm.FMMGrainSegment2D):
    """D-shaped grain segment with a single offset planar slot."""

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        slot_offset: float,
        inhibited_surfaces: grain_segment.InhibitedSurfaces | None = None,
        grid_resolution: int = grain_fmm.DEFAULT_GRID_RESOLUTION_2D,
        density_ratio: float = 1.0,
        web_resolution: int = grain_fmm.DEFAULT_WEB_RESOLUTION_2D,
    ) -> None:
        """
        Initialize a D-grain segment.

        Args:
            length: Segment length [m].
            outer_diameter: Outer diameter [m].
            slot_offset: Distance from the grain center to the slot face [m].
            inhibited_surfaces: Surfaces inhibited from burning.
            grid_resolution: Grid points per axis of the cross-section.
            density_ratio: Ratio of real to ideal propellant density.
            web_resolution: Web levels sampled for the burn area and face area tables.
        """
        self.slot_offset = slot_offset

        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=grid_resolution,
            density_ratio=density_ratio,
            web_resolution=web_resolution,
        )

    def validate(self) -> None:
        """Validate D-grain segment geometry."""
        super().validate()

        if not self.slot_offset >= 0:
            raise grain.GrainGeometryError(
                f"Slot offset must be non-negative, got {self.slot_offset}"
            )
        max_slot_offset = self.outer_diameter / 2
        if not self.slot_offset < max_slot_offset:
            raise grain.GrainGeometryError(
                f"Slot offset ({self.slot_offset}) must be less than "
                f"half the outer diameter ({max_slot_offset})"
            )

    def get_port_wall_distance(self) -> npt.NDArray[np.float64]:
        """Return the signed distance to the slot face, with the port past it."""
        map_x = self.get_coordinate_grids()[0]
        return self.normalize(self.slot_offset) - map_x

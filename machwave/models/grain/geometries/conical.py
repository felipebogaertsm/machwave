import numpy as np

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

    def generate_initial_face_map(self) -> np.typing.NDArray[np.int_]:
        """Return the initial face map for the conical port."""
        map_x, map_y, map_z = self.get_coordinate_grids()
        core_map = self.get_empty_face_map()

        upper_core_normalized = self.normalize(self.upper_core_diameter)
        lower_core_normalized = self.normalize(self.lower_core_diameter)

        radius = np.sqrt(map_x**2 + map_y**2)
        # map_z is 1 at the aft (nozzle) slice and 0 at the forward (bulkhead) slice.
        core_diameter = (
            map_z * (lower_core_normalized - upper_core_normalized)
            + upper_core_normalized
        )

        core_map[radius < core_diameter / 2] = 0

        return core_map

import numpy as np
import numpy.typing as npt

import machwave.core.signed_distance as signed_distance
import machwave.models.grain as grain
import machwave.models.grain.fmm as grain_fmm
import machwave.models.grain.segment as grain_segment


class MultiPortGrainSegment(grain_fmm.FMMGrainSegment2D):
    """Grain segment with multiple circular ports arranged radially."""

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        port_diameter: float,
        port_radial_count: float,
        port_level_count: float,
        inhibited_surfaces: grain_segment.InhibitedSurfaces | None = None,
        grid_resolution: int = grain_fmm.DEFAULT_GRID_RESOLUTION_2D,
        density_ratio: float = 1.0,
        web_resolution: int = grain_fmm.DEFAULT_WEB_RESOLUTION_2D,
    ) -> None:
        """
        Initialize a multi-port grain segment.

        Args:
            length: Segment length [m].
            outer_diameter: Outer diameter [m].
            port_diameter: Diameter of each port [m].
            port_radial_count: Number of ports per concentric ring.
            port_level_count: Number of concentric rings of ports.
            inhibited_surfaces: Surfaces inhibited from burning.
            grid_resolution: Grid points per axis of the cross-section.
            density_ratio: Ratio of real to ideal propellant density.
            web_resolution: Web levels sampled for the burn area and face area tables.
        """
        self.port_diameter = port_diameter
        self.port_radial_count = int(port_radial_count)
        self.port_level_count = int(port_level_count)

        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=grid_resolution,
            density_ratio=density_ratio,
            web_resolution=web_resolution,
        )

    def validate(self) -> None:
        """Validate multi-port segment geometry."""
        super().validate()

        if not self.port_diameter > 0:
            raise grain.GrainGeometryError(
                f"Port diameter must be positive, got {self.port_diameter}"
            )
        if not self.port_level_count > 0:
            raise grain.GrainGeometryError(
                f"Port level count must be positive, got {self.port_level_count}"
            )
        max_port_size = self.outer_diameter / 2
        total_port_size = self.port_level_count * self.port_diameter
        if not total_port_size < max_port_size:
            raise grain.GrainGeometryError(
                f"Total port size ({total_port_size}) must be less than "
                f"half the outer diameter ({max_port_size})"
            )
        if not self.port_radial_count > 0:
            raise grain.GrainGeometryError(
                f"Port radial count must be positive, got {self.port_radial_count}"
            )

    def get_port_wall_distance(self) -> npt.NDArray[np.float64]:
        """Return the signed distance to the circular ports."""
        map_x, map_y = self.get_coordinate_grids()
        port_radius = self.normalize(self.port_diameter) / 2

        ports = []
        for radial_index in range(self.port_radial_count):
            angle = 2 * np.pi * radial_index / self.port_radial_count
            for level in range(self.port_level_count):
                radial_distance = level / self.port_level_count
                center = (
                    radial_distance * np.cos(angle),
                    radial_distance * np.sin(angle),
                )
                ports.append(
                    signed_distance.get_circle(map_x, map_y, center, port_radius)
                )
        return signed_distance.get_union(*ports)

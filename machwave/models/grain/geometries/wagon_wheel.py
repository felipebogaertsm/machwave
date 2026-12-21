import numpy as np
import numpy.typing as npt

import machwave.core.conversions as conversions
import machwave.core.signed_distance as signed_distance
import machwave.models.grain as grain
import machwave.models.grain.fmm as grain_fmm
import machwave.models.grain.segment as grain_segment


class WagonWheelGrainSegment(grain_fmm.FMMGrainSegment2D):
    """Wagon-wheel grain segment with a central core and radial spoke ports."""

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        core_diameter: float,
        number_of_ports: int,
        port_inner_diameter: float,
        port_outer_diameter: float,
        port_angular_width: float,
        inhibited_surfaces: grain_segment.InhibitedSurfaces | None = None,
        grid_resolution: int = grain_fmm.DEFAULT_GRID_RESOLUTION_2D,
        density_ratio: float = 1.0,
        web_resolution: int = grain_fmm.DEFAULT_WEB_RESOLUTION_2D,
    ) -> None:
        """
        Initialize a wagon-wheel grain segment.

        Args:
            length: Segment length [m].
            outer_diameter: Outer diameter [m].
            core_diameter: Central core diameter [m].
            number_of_ports: Number of radial spoke ports (must be even).
            port_inner_diameter: Inner radial extent of each spoke port [m].
            port_outer_diameter: Outer radial extent of each spoke port [m].
            port_angular_width: Angular width of each spoke port [deg].
            inhibited_surfaces: Surfaces inhibited from burning.
            grid_resolution: Grid points per axis of the cross-section.
            density_ratio: Ratio of real to ideal propellant density.
            web_resolution: Web levels sampled for the burn area and face area tables.
        """
        self.core_diameter = core_diameter
        self.number_of_ports = int(number_of_ports)
        self.port_inner_diameter = port_inner_diameter
        self.port_outer_diameter = port_outer_diameter
        self.port_angular_width = port_angular_width

        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=grid_resolution,
            density_ratio=density_ratio,
            web_resolution=web_resolution,
        )

    def validate(self) -> None:
        """Validate wagon-wheel segment geometry."""
        super().validate()

        if not self.number_of_ports > 0:
            raise grain.GrainGeometryError(
                f"Number of ports must be positive, got {self.number_of_ports}"
            )
        if not self.number_of_ports < 12:
            raise grain.GrainGeometryError(
                f"Number of ports must be less than 12, got {self.number_of_ports}"
            )
        if not self.number_of_ports % 2 == 0:
            raise grain.GrainGeometryError(
                f"Number of ports must be even, got {self.number_of_ports}"
            )
        if not isinstance(self.number_of_ports, int):
            raise grain.GrainGeometryError(
                f"Number of ports must be an integer, got {type(self.number_of_ports).__name__}"
            )
        if not self.port_inner_diameter > self.core_diameter:
            raise grain.GrainGeometryError(
                f"Port inner diameter ({self.port_inner_diameter}) must be greater than "
                f"core diameter ({self.core_diameter})"
            )
        if not self.port_outer_diameter > self.port_inner_diameter:
            raise grain.GrainGeometryError(
                f"Port outer diameter ({self.port_outer_diameter}) must be greater than "
                f"port inner diameter ({self.port_inner_diameter})"
            )
        if not self.port_angular_width > 0:
            raise grain.GrainGeometryError(
                f"Port angular width must be positive, got {self.port_angular_width}"
            )
        max_angular_width = 360 / self.number_of_ports
        if not self.port_angular_width < max_angular_width:
            raise grain.GrainGeometryError(
                f"Port angular width ({self.port_angular_width}) must be less than "
                f"{max_angular_width} (360 / {self.number_of_ports})"
            )

    def get_port_wall_distance(self) -> npt.NDArray[np.float64]:
        """Return the signed distance to the central core and the spoke ports."""
        map_x, map_y = self.get_coordinate_grids()
        ports = [
            signed_distance.get_circle(
                map_x, map_y, (0.0, 0.0), self.normalize(self.core_diameter) / 2
            )
        ]
        for port_index in range(self.number_of_ports):
            ports.append(
                signed_distance.get_annular_sector(
                    map_x,
                    map_y,
                    inner_radius=self.normalize(self.port_inner_diameter) / 2,
                    outer_radius=self.normalize(self.port_outer_diameter) / 2,
                    center_angle=2 * np.pi * port_index / self.number_of_ports,
                    half_angle=conversions.convert_degrees_to_radians(
                        self.port_angular_width / 2
                    ),
                )
            )
        return signed_distance.get_union(*ports)

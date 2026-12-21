import numpy as np
import numpy.typing as npt

import machwave.core.signed_distance as signed_distance
import machwave.models.grain as grain
import machwave.models.grain.fmm as grain_fmm
import machwave.models.grain.segment as grain_segment

# the first point faces -y [rad]
_FIRST_POINT_ANGLE = -np.pi / 2


class StarGrainSegment(grain_fmm.FMMGrainSegment2D):
    """Star grain segment with a radial point pattern as the port."""

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        number_of_points: int,
        point_length: float,
        point_width: float,
        inhibited_surfaces: grain_segment.InhibitedSurfaces | None = None,
        grid_resolution: int = grain_fmm.DEFAULT_GRID_RESOLUTION_2D,
        density_ratio: float = 1.0,
        web_resolution: int = grain_fmm.DEFAULT_WEB_RESOLUTION_2D,
    ) -> None:
        """
        Initialize a star grain segment.

        Args:
            length: Segment length [m].
            outer_diameter: Outer diameter [m].
            number_of_points: Number of star points (must be < 12).
            point_length: Radial length of each point [m].
            point_width: Width of each point at the base [m].
            inhibited_surfaces: Surfaces inhibited from burning.
            grid_resolution: Grid points per axis of the cross-section.
            density_ratio: Ratio of real to ideal propellant density.
            web_resolution: Web levels sampled for the burn area and face area tables.
        """
        self.number_of_points = int(number_of_points)
        self.point_length = point_length
        self.point_width = point_width

        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=grid_resolution,
            density_ratio=density_ratio,
            web_resolution=web_resolution,
        )

    def validate(self) -> None:
        """Validate star segment geometry."""
        super().validate()

        if not self.number_of_points > 0:
            raise grain.GrainGeometryError(
                f"Number of points must be positive, got {self.number_of_points}"
            )
        if not self.number_of_points < 12:
            raise grain.GrainGeometryError(
                f"Number of points must be less than 12, got {self.number_of_points}"
            )
        if not isinstance(self.number_of_points, int):
            raise grain.GrainGeometryError(
                f"Number of points must be an integer, got {type(self.number_of_points).__name__}"
            )
        if not self.point_length > 0:
            raise grain.GrainGeometryError(
                f"Point length must be positive, got {self.point_length}"
            )
        if not self.point_width > 0:
            raise grain.GrainGeometryError(
                f"Point width must be positive, got {self.point_width}"
            )

    def get_port_wall_distance(self) -> npt.NDArray[np.float64]:
        """Return the signed distance to the star port, a union of triangular points."""
        map_x, map_y = self.get_coordinate_grids()
        point_length = self.normalize(self.point_length)
        half_point_width = self.normalize(self.point_width) / 2

        points = []
        for i in range(self.number_of_points):
            point_angle = 2 * np.pi * i / self.number_of_points + _FIRST_POINT_ANGLE
            along_point = np.array([np.cos(point_angle), np.sin(point_angle)])
            across_point = np.array([-along_point[1], along_point[0]])
            points.append(
                signed_distance.get_polygon(
                    map_x,
                    map_y,
                    [
                        half_point_width * across_point,
                        point_length * along_point,
                        -half_point_width * across_point,
                    ],
                )
            )
        return signed_distance.get_union(*points)

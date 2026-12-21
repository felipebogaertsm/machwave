import numpy as np

import machwave.core.signed_distance as signed_distance
import machwave.models.grain as grain
import machwave.models.grain.fmm as grain_fmm
import machwave.models.grain.segment as grain_segment


class FinocylGrainSegment(grain_fmm.FMMGrainSegment3D):
    """Grain segment with a central bore and radial fins over part of its length."""

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        core_diameter: float,
        number_of_fins: int,
        fin_length: float,
        fin_width: float,
        finned_length: float,
        fin_axial_offset: float = 0.0,
        transition_length: float = 0.0,
        inhibited_surfaces: grain_segment.InhibitedSurfaces | None = None,
        grid_resolution: int = grain_fmm.DEFAULT_GRID_RESOLUTION_3D,
        density_ratio: float = 1.0,
        web_resolution: int = grain_fmm.DEFAULT_WEB_RESOLUTION_3D,
    ) -> None:
        """
        Initialize a finocyl grain segment.

        Args:
            length: Segment length [m].
            outer_diameter: Outer diameter [m].
            core_diameter: Central bore diameter [m].
            number_of_fins: Number of evenly spaced radial fins.
            fin_length: Radial penetration of each fin, measured from the bore
                edge.
            fin_width: Tangential thickness of each fin slot [m].
            finned_length: Axial extent of the finned section [m].
            fin_axial_offset: Axial position where the finned section begins,
                measured from the aft (nozzle) end [m].
            transition_length: Axial length over which the fins taper linearly in
                depth between full depth and the surrounding cylindrical bore,
                applied at each interface between the finned and cylindrical
                sections. A value of 0.0 gives an abrupt step [m].
            inhibited_surfaces: Surfaces inhibited from burning.
            grid_resolution: Grid points per axis of the cross-section.
            density_ratio: Ratio of real to ideal propellant density.
            web_resolution: Web levels sampled for the burn area table.
        """
        self.core_diameter = core_diameter
        self.number_of_fins = int(number_of_fins)
        self.fin_length = fin_length
        self.fin_width = fin_width
        self.finned_length = finned_length
        self.fin_axial_offset = fin_axial_offset
        self.transition_length = transition_length

        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=grid_resolution,
            density_ratio=density_ratio,
            web_resolution=web_resolution,
        )

    def validate(self) -> None:
        """Validate finocyl segment geometry."""
        super().validate()

        if not self.core_diameter > 0:
            raise grain.GrainGeometryError(
                f"Core diameter must be positive, got {self.core_diameter}"
            )
        if not self.core_diameter < self.outer_diameter:
            raise grain.GrainGeometryError(
                f"Core diameter ({self.core_diameter}) must be less than "
                f"outer diameter ({self.outer_diameter})"
            )
        if not isinstance(self.number_of_fins, int):
            raise grain.GrainGeometryError(
                f"Number of fins must be an integer, got "
                f"{type(self.number_of_fins).__name__}"
            )
        if not self.number_of_fins > 0:
            raise grain.GrainGeometryError(
                f"Number of fins must be positive, got {self.number_of_fins}"
            )
        if not self.number_of_fins < 12:
            raise grain.GrainGeometryError(
                f"Number of fins must be less than 12, got {self.number_of_fins}"
            )
        if not self.fin_length > 0:
            raise grain.GrainGeometryError(
                f"Fin length must be positive, got {self.fin_length}"
            )
        if not self.fin_width > 0:
            raise grain.GrainGeometryError(
                f"Fin width must be positive, got {self.fin_width}"
            )

        fin_tip_diameter = self.core_diameter + 2 * self.fin_length
        if not fin_tip_diameter < self.outer_diameter:
            raise grain.GrainGeometryError(
                f"Fin tip diameter ({fin_tip_diameter}) must be less than "
                f"outer diameter ({self.outer_diameter})"
            )

        if self.number_of_fins >= 2:
            fin_tip_radius = self.core_diameter / 2 + self.fin_length
            max_fin_width = 2 * fin_tip_radius * np.tan(np.pi / self.number_of_fins)
            if not self.fin_width < max_fin_width:
                raise grain.GrainGeometryError(
                    f"Fin width ({self.fin_width}) must be less than "
                    f"{max_fin_width} to avoid overlapping fins"
                )

        if not self.finned_length > 0:
            raise grain.GrainGeometryError(
                f"Finned length must be positive, got {self.finned_length}"
            )
        if not self.finned_length <= self.length:
            raise grain.GrainGeometryError(
                f"Finned length ({self.finned_length}) must not exceed "
                f"segment length ({self.length})"
            )
        if not self.fin_axial_offset >= 0:
            raise grain.GrainGeometryError(
                f"Fin axial offset must be non-negative, got {self.fin_axial_offset}"
            )
        if not self.fin_axial_offset + self.finned_length <= self.length:
            raise grain.GrainGeometryError(
                f"Finned section (offset {self.fin_axial_offset} + length "
                f"{self.finned_length}) must fit within the segment length "
                f"({self.length})"
            )
        if not self.transition_length >= 0:
            raise grain.GrainGeometryError(
                f"Transition length must be non-negative, got {self.transition_length}"
            )

        tapering_interfaces = (self.fin_axial_offset > 0) + (
            self.fin_axial_offset + self.finned_length < self.length
        )
        if not tapering_interfaces * self.transition_length <= self.finned_length:
            raise grain.GrainGeometryError(
                f"Transition length ({self.transition_length}) is too large for the "
                f"fins to reach full depth over a finned length of "
                f"{self.finned_length} with {tapering_interfaces} tapering "
                f"interface(s)"
            )

    def _get_fin_depth_section(self, core_radius: float) -> list[tuple[float, float]]:
        """
        Return the outline of one fin in the plane along it and the axis.

        Vertices are `(distance along the fin from the axis, axial position from the
        aft end)`. The tip tapers linearly from the bore to full depth over the
        transition length at each interface with a cylindrical section.

        Args:
            core_radius: Bore radius [fraction of the outer radius].

        Returns:
            Outline vertices [fraction of the outer radius].
        """
        fin_tip_radius = core_radius + self.normalize(self.fin_length)
        transition_length = self.normalize(self.transition_length)
        fin_start = self.normalize(self.fin_axial_offset)
        fin_end = self.normalize(self.fin_axial_offset + self.finned_length)
        overhang = self._get_port_overhang()

        if self.fin_axial_offset > 0:
            aft_vertices = [
                (0.0, fin_start),
                (core_radius, fin_start),
                (fin_tip_radius, fin_start + transition_length),
            ]
        else:
            aft_vertices = [(0.0, -overhang), (fin_tip_radius, -overhang)]

        if self.fin_axial_offset + self.finned_length < self.length:
            forward_vertices = [
                (fin_tip_radius, fin_end - transition_length),
                (core_radius, fin_end),
                (0.0, fin_end),
            ]
        else:
            forward_end = self.normalize(self.length) + overhang
            forward_vertices = [(fin_tip_radius, forward_end), (0.0, forward_end)]

        return aft_vertices + forward_vertices

    def get_port_wall_distance(self) -> np.typing.NDArray[np.float64]:
        """
        Return the signed distance to the finocyl port, the bore joined to the fins.

        Each fin is the slab across its width intersected with its depth section
        along the axis, so its zero level is exact and its magnitude is slightly low
        just outside its edges.
        """
        map_x, map_y, map_z = self.get_coordinate_grids()
        core_radius = self.normalize(self.core_diameter) / 2
        half_fin_width = self.normalize(self.fin_width) / 2
        fin_depth_section = self._get_fin_depth_section(core_radius)

        fins = []
        for i in range(self.number_of_fins):
            theta = 2 * np.pi / self.number_of_fins * i
            across_fin = np.cos(theta) * map_x + np.sin(theta) * map_y
            along_fin = np.sin(theta) * map_x - np.cos(theta) * map_y
            fins.append(
                signed_distance.get_intersection(
                    np.abs(across_fin) - half_fin_width,
                    signed_distance.get_polygon(along_fin, map_z, fin_depth_section),
                )
            )
        bore = signed_distance.get_circle(map_x, map_y, (0.0, 0.0), core_radius)
        return signed_distance.get_union(bore, *fins)

from abc import ABC, abstractmethod
from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray
from scipy import integrate
from scipy.interpolate import interp1d

import machwave.core.geometric as geometric
import machwave.core.mechanics as mechanics
import machwave.core.signed_distance as signed_distance
import machwave.models.grain as grain
import machwave.models.grain.base as grain_base

from . import base as fmm_base
from . import contours as fmm_contours

# measured: burn area within 0.3 % root mean square of the traced front at 400 nodes
WEB_LEVEL_COUNT = 200


def _get_circle_crossing(
    inside_point: NDArray[np.float64],
    outside_point: NDArray[np.float64],
    radius: float,
) -> NDArray[np.float64]:
    """Return the point where a segment leaves a circle centered on the origin."""
    direction = outside_point - inside_point
    quadratic = float(direction @ direction)
    linear = 2.0 * float(inside_point @ direction)
    constant = float(inside_point @ inside_point) - radius**2
    fraction = (-linear + np.sqrt(linear**2 - 4.0 * quadratic * constant)) / (
        2.0 * quadratic
    )
    return (inside_point + fraction * direction)[np.newaxis, :]


def _get_table_interpolator(
    web_levels: NDArray[np.float64], table: NDArray[np.float64]
) -> Callable[[float], float]:
    """Return a linear interpolator of a table, held at its end values outside."""
    return interp1d(
        web_levels,
        table,
        bounds_error=False,
        fill_value=(float(table[0]), float(table[-1])),  # type: ignore[arg-type]
        assume_sorted=True,
    )


class FMMGrainSegment2D(fmm_base.FMMGrainSegment, grain.GrainSegment2D, ABC):
    """Fast Marching Method (FMM) implementation for 2D grain segment."""

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        inhibited_surfaces: grain_base.InhibitedSurfaces | None = None,
        grid_resolution: int = fmm_base.DEFAULT_2D_GRID_RESOLUTION,
        density_ratio: float = 1.0,
    ) -> None:
        self.face_area_interpolator: Callable[[float], float] | None = None
        self.burn_area_interpolator: Callable[[float], float] | None = None
        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=grid_resolution,
            density_ratio=density_ratio,
        )

    def get_coordinate_grids(self) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """
        Return the coordinate grids `(map_x, map_y)`.

        Each array has shape `(grid_resolution, grid_resolution)` and ranges from -1
        to 1.
        """
        if self.coordinate_grids is None:
            map_x, map_y = np.meshgrid(
                np.linspace(-1, 1, self.grid_resolution, dtype=np.float64),
                np.linspace(-1, 1, self.grid_resolution, dtype=np.float64),
            )
            self.coordinate_grids = (map_x, map_y)
        return self.coordinate_grids

    def get_outer_diameter_mask(self) -> NDArray[np.bool_]:
        """Return a boolean mask of the points on or outside the unit circle."""
        if self.outer_diameter_mask is None:
            map_x, map_y = self.get_coordinate_grids()
            self.outer_diameter_mask = (map_x**2 + map_y**2) >= 1
        return self.outer_diameter_mask

    @abstractmethod
    def get_port_wall_distance(self) -> NDArray[np.float64]:
        """
        Return the signed distance to the port wall on the coordinate grids.

        Negative in the port and positive in the propellant [normalized radius], and
        close to the true distance within one node spacing of the wall. Ports may be
        joined with `signed_distance.get_union`. The casing and the inhibited surfaces
        are applied by this class, not by the geometry.

        References:
            Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods (2nd
            ed.). Cambridge University Press. Sec. 6.9 (p. 72), the signed distance
            as initial data, accurate near the front.
        """
        pass

    def get_initial_port_area(self) -> float:
        """
        Return the port area before ignition [m^2], enclosed by the port wall.

        The zero contour of the port, clipped at the casing, is traced and its area
        summed with the shoelace formula.

        References:
            Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods (2nd
            ed.). Cambridge University Press. Sec. 6.8 (p. 71): Eq. 6.41, the area
            enclosed by the zero level set, and the traced contour with quadrature
            for an accurate value.
        """
        port = signed_distance.get_intersection(
            self.get_port_wall_distance(), self._get_casing()
        )
        closed_port = np.pad(port, 1, constant_values=float(np.max(port)))
        area_in_cells = sum(
            geometric.get_polygon_signed_area(contour)
            for contour in fmm_contours.get_iso_contours(closed_port, 0.0)
        )
        return float(self.cells_to_square_meters(abs(area_in_cells)))

    def _get_casing(self) -> NDArray[np.float64]:
        map_x, map_y = self.get_coordinate_grids()
        casing_radius = self.normalize(0.5 * self.outer_diameter)
        return signed_distance.get_circle(map_x, map_y, (0.0, 0.0), casing_radius)

    def _get_port(self) -> NDArray[np.float64]:
        return self.get_port_wall_distance()

    def _inhibit(self, port: np.ndarray) -> np.ma.MaskedArray:
        """
        Return the port clipped at the casing, with the inhibited surfaces applied.

        An exposed outer surface adds the casing to the initial burning surface and
        leaves the outside unmasked for the solve, which masks it again. An inhibited
        port is masked.
        """
        casing = self._get_casing()
        clipped_port = signed_distance.get_intersection(port, casing)
        initial_burning_surface = clipped_port
        excluded_mask = np.zeros(clipped_port.shape, dtype=bool)
        if self.inhibited_surfaces.outer_surface:
            excluded_mask |= self.get_outer_diameter_mask()
        else:
            initial_burning_surface = signed_distance.get_union(
                initial_burning_surface, -casing
            )
        if self.inhibited_surfaces.inner_surface:
            excluded_mask |= clipped_port <= 0
        return np.ma.MaskedArray(initial_burning_surface, excluded_mask)

    def _solve(self, initial_burning_surface: np.ma.MaskedArray) -> np.ndarray:
        regression_map = super()._solve(initial_burning_surface)
        return np.ma.MaskedArray(
            np.ma.getdata(regression_map),
            mask=np.ma.getmaskarray(regression_map) | self.get_outer_diameter_mask(),
        )

    def _get_contour_field(self) -> NDArray[np.float64]:
        """
        Return the regression map to trace, defined on the whole grid.

        Past an exposed casing the field keeps the solved distance, negative outside.
        Past an inhibited wall the regression slope continues, so fronts cross the
        wall instead of tracing along it.
        """
        regression_map = self.get_regression_map()
        contour_field = np.asarray(np.ma.getdata(regression_map), dtype=np.float64)
        inhibited_mask = np.ma.getmaskarray(regression_map)
        if not self.inhibited_surfaces.outer_surface:
            inhibited_mask = inhibited_mask & ~self.get_outer_diameter_mask()

        grid_spacing = self.get_radial_grid_spacing()
        return fmm_base.extrapolate_past_wall(
            contour_field, inhibited_mask, (grid_spacing, grid_spacing)
        )

    def _split_into_burning_pieces(
        self, contour: NDArray[np.float64]
    ) -> list[NDArray[np.float64]]:
        """
        Split a contour at inhibited cells and clip it at an inhibited casing.

        Past an exposed casing the field is negative, so a front at a positive web
        distance stays inside it and the front at ignition lies on it.
        """
        segment_midpoints = (contour[1:] + contour[:-1]) / 2
        midpoint_cells = np.rint(segment_midpoints).astype(np.intp)
        inhibited_core_mask = (
            np.ma.getmaskarray(self.get_regression_map())
            & ~self.get_outer_diameter_mask()
        )
        burning = ~inhibited_core_mask[midpoint_cells[:, 0], midpoint_cells[:, 1]]

        run_edges = np.flatnonzero(np.diff(np.concatenate(([0], burning, [0]))))
        pieces = [
            contour[start : end + 1]
            for start, end in zip(run_edges[::2], run_edges[1::2])
        ]
        if not self.inhibited_surfaces.outer_surface:
            return pieces
        return [clipped for piece in pieces for clipped in self._clip_to_casing(piece)]

    def _clip_to_casing(
        self, contour: NDArray[np.float64]
    ) -> list[NDArray[np.float64]]:
        """Return the pieces of a contour inside the casing, ending on the casing."""
        axis_index = (self.grid_resolution - 1) / 2
        offset = contour - axis_index
        is_inside = np.hypot(offset[:, 0], offset[:, 1]) <= axis_index

        pieces = []
        run_edges = np.flatnonzero(np.diff(np.concatenate(([0], is_inside, [0]))))
        for start, end in zip(run_edges[::2], run_edges[1::2]):
            piece = [offset[start:end]]
            if start > 0:
                piece.insert(
                    0,
                    _get_circle_crossing(offset[start], offset[start - 1], axis_index),
                )
            if end < len(offset):
                piece.append(
                    _get_circle_crossing(offset[end - 1], offset[end], axis_index)
                )
            clipped = np.vstack(piece)
            if len(clipped) > 1:
                pieces.append(clipped + axis_index)
        return pieces

    def get_contours(self, web_distance: float) -> list[NDArray[np.float64]]:
        """
        Return the burning front at the given web distance.

        Each contour is an `(N, 2)` array of `(row, col)` points. A front that
        meets an inhibited wall is an open piece ending at the wall.
        """
        return self._get_burning_contours(
            self._get_contour_field(), self.normalize(web_distance)
        )

    def _get_burning_contours(
        self, contour_field: NDArray[np.float64], web_level: float
    ) -> list[NDArray[np.float64]]:
        return [
            piece
            for contour in fmm_contours.get_iso_contours(contour_field, web_level)
            for piece in self._split_into_burning_pieces(contour)
        ]

    def _get_contours_length(self, contours: list[NDArray[np.float64]]) -> float:
        """Return the summed length of the contours [m]."""
        return float(
            sum(
                self.cells_to_meters(fmm_contours.get_length(contour))
                for contour in contours
            )
        )

    def _build_area_tables(
        self,
    ) -> tuple[Callable[[float], float], Callable[[float], float]]:
        """
        Return the face area and burn area interpolators, traced in one pass.

        The burning perimeter is traced at evenly spaced web levels from zero to the
        web thickness. The face area is the initial face area minus the integral of
        the perimeter over the web burned, used as computed.

        References:
            Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods (2nd
            ed.). Cambridge University Press. Sec. 6.8 (p. 71): Eq. 6.42, the length
            of a level set, taken from the traced contour instead of a smeared delta
            function.
        """
        web_levels = np.linspace(
            0.0, self.normalize(self.get_web_thickness()), WEB_LEVEL_COUNT
        )
        contour_field = self._get_contour_field()
        burning_perimeters = np.array(
            [
                self._get_contours_length(
                    self._get_burning_contours(contour_field, float(web_level))
                )
                for web_level in web_levels
            ]
        )
        web_distances = np.asarray(self.denormalize(web_levels), dtype=np.float64)
        initial_face_area = (
            geometric.get_circle_area(self.outer_diameter)
            - self.get_initial_port_area()
        )
        face_areas = initial_face_area - integrate.cumulative_trapezoid(
            burning_perimeters, web_distances, initial=0.0
        )
        lengths = np.array(
            [self.get_length(float(web_distance)) for web_distance in web_distances]
        )
        burn_areas = burning_perimeters * lengths + self.exposed_end_count * np.maximum(
            face_areas, 0.0
        )
        return (
            _get_table_interpolator(web_levels, face_areas),
            _get_table_interpolator(web_levels, burn_areas),
        )

    def get_face_area_interpolator(self) -> Callable[[float], float]:
        """
        Return an interpolator mapping normalized web distance to face area [m^2].

        Values are as computed and may fall slightly below zero at the web thickness.
        """
        if self.face_area_interpolator is None:
            self.face_area_interpolator, self.burn_area_interpolator = (
                self._build_area_tables()
            )
        return self.face_area_interpolator

    def get_face_area(self, web_distance: float) -> float:
        """Return the face area at the given web distance [m^2], at least zero."""
        web_distance_normalized = self.normalize(web_distance)
        return max(
            0.0, float(self.get_face_area_interpolator()(web_distance_normalized))
        )

    def get_port_area(self, web_distance: float) -> float:
        """Return the open cross-sectional port area [m^2]."""
        face_area = self.get_face_area(web_distance)
        return geometric.get_circle_area(self.outer_diameter) - face_area

    def get_burn_area_interpolator(self) -> Callable[[float], float]:
        """Return an interpolator mapping normalized web distance to burn area [m^2]."""
        if self.burn_area_interpolator is None:
            self.face_area_interpolator, self.burn_area_interpolator = (
                self._build_area_tables()
            )
        return self.burn_area_interpolator

    def get_burn_area(self, web_distance: float) -> float:
        """Return burn area [m^2] at a given web distance."""
        if web_distance > self.get_web_thickness():
            return 0.0
        web_distance_normalized = self.normalize(web_distance)
        value = float(self.get_burn_area_interpolator()(web_distance_normalized))
        return max(0.0, value)

    def get_core_perimeter(self, web_distance: float) -> float:
        """Return the perimeter of the open core at the given web distance."""
        return self._get_contours_length(self.get_contours(web_distance))

    def get_core_area(self, web_distance: float) -> float:
        """
        Return the core (internal) area [m^2] at the given web distance.

        Computed as `perimeter * length` (2D approximation).
        """
        return self.get_core_perimeter(web_distance) * self.get_length(web_distance)

    def _validate_web_distance(self, web_distance: float) -> None:
        """
        Validate that web distance does not exceed web thickness.

        Raises:
            GrainGeometryError: If web distance exceeds web thickness.
        """
        if web_distance > self.get_web_thickness():
            raise grain.GrainGeometryError(
                "The web distance traveled is greater than the grain segment's web thickness."
            )

    def _find_solid_material_indices(
        self, web_distance: float
    ) -> tuple[NDArray[np.int_], NDArray[np.int_]]:
        """
        Get indices of active material at given web distance.

        Args:
            web_distance: Web distance traveled [m].

        Returns:
            Tuple of (y_indices, x_indices) for active material.

        Raises:
            GrainGeometryError: If no active material is found.
        """
        y_indices, x_indices = self._get_solid_indices(web_distance)

        if len(x_indices) == 0 or len(y_indices) == 0:
            raise grain.GrainGeometryError(
                "No active material found at the given web distance."
            )

        return y_indices, x_indices

    def _indices_to_grid_coordinates(
        self, y_indices: NDArray[np.int_], x_indices: NDArray[np.int_]
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """
        Convert indices to normalized coordinates centered at origin.

        Args:
            y_indices: Y-axis indices from face map.
            x_indices: X-axis indices from face map.

        Returns:
            Tuple of (x_grid, y_grid) in normalized units.
        """
        grid_center_index = (self.grid_resolution - 1) / 2
        x_grid = (x_indices - grid_center_index).astype(np.float64)
        y_grid = (y_indices - grid_center_index).astype(np.float64)
        return x_grid, y_grid

    def get_center_of_gravity(self, web_distance: float) -> NDArray[np.float64]:
        """
        Return the center of gravity of a 2D FMM grain segment.

        Args:
            web_distance: Web distance traveled [m].

        Returns:
            Center of gravity as `(x, y, z)` [m], measured from the segment port.
        """
        self._validate_web_distance(web_distance)
        y_indices, x_indices = self._find_solid_material_indices(web_distance)
        x_grid, y_grid = self._indices_to_grid_coordinates(y_indices, x_indices)

        # Convert to physical coordinates
        x_denormalized = np.asarray(self.cells_to_meters(x_grid), dtype=np.float64)
        y_denormalized = np.asarray(self.cells_to_meters(y_grid), dtype=np.float64)

        # Axial bounds accounting for end face inhibition
        lower_end_recession = (
            web_distance if not self.inhibited_surfaces.lower_end else 0.0
        )
        upper_end_recession = (
            web_distance if not self.inhibited_surfaces.upper_end else 0.0
        )
        axial_center_of_gravity_position = (
            lower_end_recession + (self.length - upper_end_recession)
        ) / 2.0

        z_denormalized = np.full_like(x_denormalized, axial_center_of_gravity_position)

        return mechanics.get_center_of_gravity(
            x_denormalized, y_denormalized, z_denormalized
        )

    def get_moment_of_inertia(
        self, ideal_density: float, web_distance: float = 0.0
    ) -> NDArray[np.float64]:
        """
        Calculate the moment of inertia tensor at the segment's its center of gravity.

        Args:
            web_distance: Web distance traveled [m].
            ideal_density: Propellant ideal density [kg/m^3].

        Returns:
            A 3x3 inertia tensor [kg-m^2].
        """
        self._validate_web_distance(web_distance)
        y_indices, x_indices = self._find_solid_material_indices(web_distance)
        x_grid, y_grid = self._indices_to_grid_coordinates(y_indices, x_indices)

        current_length = self.get_length(web_distance)

        # Convert to meters
        x_denormalized = np.asarray(self.cells_to_meters(x_grid), dtype=np.float64)
        y_denormalized = np.asarray(self.cells_to_meters(y_grid), dtype=np.float64)

        # Radial CoG from the same coordinates, avoiding an index re-extraction.
        # Axial CoG is unused here: 2D elements have no axial spread.
        center_of_gravity = mechanics.get_center_of_gravity(
            x_denormalized, y_denormalized, np.zeros_like(x_denormalized)
        )

        # Coordinates relative to the center of gravity
        x_relative = x_denormalized - center_of_gravity[1]
        y_relative = y_denormalized - center_of_gravity[2]
        z_relative = np.zeros_like(x_relative)  # 2D grain, no z variation in elements

        # Total mass
        total_volume = self.get_volume(web_distance)
        total_mass = total_volume * ideal_density * self.density_ratio

        # Mass per cross-sectional element
        solid_element_count = len(x_indices)
        element_mass = total_mass / solid_element_count

        # Get base inertia from point masses (radial only)
        inertia_tensor = mechanics.get_moment_of_inertia_tensor(
            x_relative, y_relative, z_relative, element_mass
        )

        # For 2D grain (uniform along axial direction), add axial contribution
        # For a uniform rod of length L with mass M: axial_inertia_contribution =
        # M*L^2/12 (about the center of gravity)
        axial_inertia_contribution = total_mass * current_length**2 / 12

        # Add axial contribution to radial axes (indices 1 and 2 in [z,x,y] system)
        inertia_tensor[1, 1] += axial_inertia_contribution  # Ixx (moment about x-axis)
        inertia_tensor[2, 2] += axial_inertia_contribution  # Iyy (moment about y-axis)

        return inertia_tensor

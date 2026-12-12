from abc import ABC, abstractmethod
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import distance_transform_edt

import machwave.common.extras as extras
import machwave.core.signed_distance as signed_distance
import machwave.models.grain as grain
import machwave.models.grain.base as grain_base

MINIMUM_GRID_RESOLUTION = 100
DEFAULT_3D_GRID_RESOLUTION = 100
# 2D star tips narrower than a node spacing are cut off from the port
DEFAULT_2D_GRID_RESOLUTION = 400


def extrapolate_past_wall(
    regression_values: NDArray[np.float64],
    excluded_mask: NDArray[np.bool_],
    grid_spacing: tuple[float, ...],
) -> NDArray[np.float64]:
    """
    Continue the regression slope past the wall so no iso level lands on it.

    Each excluded node takes the value of its nearest unexcluded node, continued
    with that node's slope over the distance between them.

    References:
        Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods (2nd
        ed.). Cambridge University Press. Sec. 11.2 (p. 130), extension from the
        closest point.
    """
    excluded_cells = np.nonzero(excluded_mask)
    nearest_cell_map = np.asarray(
        distance_transform_edt(
            excluded_mask,
            sampling=grid_spacing,
            return_distances=False,
            return_indices=True,
        )
    )
    nearest_cell = nearest_cell_map[:, excluded_mask]
    offset = np.stack(excluded_cells) - nearest_cell
    step = np.sign(offset)
    shape = np.asarray(excluded_mask.shape)[:, np.newaxis]
    behind_cell = nearest_cell - step
    has_behind_cell = np.all((behind_cell >= 0) & (behind_cell < shape), axis=0)
    behind_cell = np.clip(behind_cell, 0, shape - 1)
    has_behind_cell &= ~excluded_mask[tuple(behind_cell)]

    nearest_value = regression_values[tuple(nearest_cell)]
    behind_value = np.where(
        has_behind_cell, regression_values[tuple(behind_cell)], nearest_value
    )
    spacing = np.asarray(grid_spacing)[:, np.newaxis]
    slope = (nearest_value - behind_value) / np.linalg.norm(step * spacing, axis=0)

    extrapolated = regression_values.copy()
    extrapolated[excluded_cells] = nearest_value + slope * np.linalg.norm(
        offset * spacing, axis=0
    )
    return extrapolated


class FMMGrainSegment(grain.GrainSegment, ABC):
    """Fast Marching Method (FMM) implementation of a grain segment."""

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        inhibited_surfaces: grain_base.InhibitedSurfaces | None = None,
        grid_resolution: int = DEFAULT_3D_GRID_RESOLUTION,
        density_ratio: float = 1.0,
    ) -> None:
        """
        Initialize an FMM grain segment.

        Args:
            length: Segment length [m].
            outer_diameter: Outer diameter [m].
            inhibited_surfaces: Surfaces inhibited from burning.
            grid_resolution: Nodes per axis of the cross-section.
            density_ratio: Ratio of real to ideal propellant density.

        Raises:
            GrainGeometryError: If the segment geometry is invalid.
            MissingOptionalDependencyError: If the `fmm` extra is not installed.
        """
        extras.require("skfmm", extras.FMM)
        extras.require("skimage.measure", extras.FMM)

        self.grid_resolution = grid_resolution

        # Cache variables:
        self.coordinate_grids = None
        self.outer_diameter_mask = None
        self.initial_burning_surface = None
        self.regression_map = None
        self.web_thickness = None

        # Cache variables that only work for a specific web distance:
        self._solid_mask_web = None
        self._solid_mask = None
        self._solid_indices_web = None
        self._solid_indices = None

        super().__init__(
            length=length,
            outer_diameter=outer_diameter,
            inhibited_surfaces=inhibited_surfaces,
            density_ratio=density_ratio,
        )

    def validate(self) -> None:
        """
        Validate the internal geometry of the grain.

        Raises:
            GrainGeometryError: If the grid resolution is below the valid
                threshold.
        """
        super().validate()

        if not self.grid_resolution >= MINIMUM_GRID_RESOLUTION:
            raise grain.GrainGeometryError(
                f"Grid resolution must be at least {MINIMUM_GRID_RESOLUTION}, "
                f"got {self.grid_resolution}"
            )

    @abstractmethod
    def get_coordinate_grids(self) -> tuple:
        """Return the coordinate grids for the grain, one per spatial axis."""
        pass

    @abstractmethod
    def get_outer_diameter_mask(self) -> np.ndarray:
        """Return a boolean mask of cells outside the outer-diameter boundary."""
        pass

    def normalize(self, value: int | float) -> float:
        """
        Convert a dimensional value to a fraction of the outer radius.

        Args:
            value: Dimensional value (e.g., length) to normalize [m].

        Returns:
            Value expressed as a fraction of the outer radius.
        """
        return value / (0.5 * self.outer_diameter)

    def denormalize(
        self, value: int | float | NDArray[np.float64]
    ) -> float | NDArray[np.float64]:
        """Convert a normalized input back into a dimensional value [m]."""
        return (value / 2) * (self.outer_diameter)

    def get_radial_grid_spacing(self) -> float:
        """
        Return the distance between adjacent cross-section cells [m].

        The grid spans the outer diameter over `grid_resolution` samples, so it
        holds `grid_resolution - 1` intervals.
        """
        return self.outer_diameter / (self.grid_resolution - 1)

    def cells_to_meters(
        self, value: float | NDArray[np.float64]
    ) -> float | NDArray[np.float64]:
        """
        Convert a cell-distance value to [m].

        Args:
            value: Distance in cell units.

        Returns:
            Distance [m].
        """
        return value * self.get_radial_grid_spacing()

    def cells_to_square_meters(
        self, value: float | NDArray[np.float64]
    ) -> float | NDArray[np.float64]:
        """
        Convert a cell-area value to [m^2].

        Args:
            value: Area in cell units.

        Returns:
            Area [m^2].
        """
        return value * self.get_radial_grid_spacing() ** 2

    def get_initial_burning_surface(self) -> np.ma.MaskedArray:
        """
        Return the initial burning surface, as the zero level of a field.

        The field is at or below zero in the port and positive in the propellant.
        Masked nodes are excluded from the regression.

        References:
            Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods (2nd
            ed.). Cambridge University Press. Eq. 1.2 (p. 5), the boundary condition
            T = 0 on the initial front. Sec. 8.5 (p. 93), initial conditions for the
            fast marching method from a signed distance.
        """
        if self.initial_burning_surface is None:
            self.initial_burning_surface = self._inhibit(self.get_port_wall_distance())
        return self.initial_burning_surface

    def get_regression_map(self) -> np.ndarray:
        """
        Return the distance map for grain regression.

        Each value is the distance from the initial burning surface along the
        cross-section [normalized web], from the fast marching method (scikit-fmm).
        With no burning surface (end burner), every value is the axial burnout web,
        so the grain regresses along its length.

        References:
            Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods (2nd
            ed.). Cambridge University Press. Eq. 1.2 (p. 5), the eikonal equation
            with F = 1. Sec. 8.3 (p. 90), the update loop. Eq. 8.8 (pp. 97-98), the
            second-order upwind update, as in scikit-fmm's default order 2. Sec.
            11.4.1 (pp. 133-135), the first distances from where the front crosses
            the grid lines.
        """
        if self.regression_map is None:
            self.regression_map = self._solve(self.get_initial_burning_surface())
        return self.regression_map

    @abstractmethod
    def get_port_wall_distance(self) -> NDArray[np.float64]:
        """
        Return the signed distance to the port wall on the coordinate grids.

        Negative in the port and positive in the propellant [normalized radius], and
        close to the true distance within one node spacing of the wall. A 3D segment
        measures its axial coordinate in the same unit. Ports may be joined with
        `signed_distance.get_union`. The casing and the inhibited surfaces are applied
        by this class, not by the geometry.

        References:
            Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods (2nd
            ed.). Cambridge University Press. Sec. 6.9 (p. 72), the signed distance
            as initial data, accurate near the front.
        """
        pass

    def _get_casing(self) -> NDArray[np.float64]:
        """Return the signed distance to the casing, negative inside it."""
        map_x, map_y = self.get_coordinate_grids()[:2]
        casing_radius = self.normalize(0.5 * self.outer_diameter)
        return signed_distance.get_circle(map_x, map_y, (0.0, 0.0), casing_radius)

    def _inhibit(self, port: np.ndarray) -> np.ma.MaskedArray:
        """
        Return the port clipped at the casing, with the inhibited surfaces applied.

        The port is any field at or below zero in the port and positive in the
        propellant. An exposed outer surface adds the casing to the initial burning
        surface and leaves the outside unmasked for the solve, which masks it again.
        An inhibited port is masked.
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
        """Return the regression map [normalized web]."""
        if self.has_cross_section_regression:
            return self._compute_regression_distance(initial_burning_surface)

        # end burner: one constant everywhere, so the perimeter tracer finds no contour
        normalized_axial_web_distance = (
            self.normalize(self.length / self.exposed_end_count)
            if self.exposed_end_count
            else 0.0
        )
        return np.ma.MaskedArray(
            np.full(initial_burning_surface.shape, normalized_axial_web_distance),
            mask=np.ma.getmaskarray(initial_burning_surface),
        )

    @property
    def has_cross_section_regression(self) -> bool:
        """Return whether some unmasked node is on or inside the burning surface."""
        surface = self.get_initial_burning_surface()
        is_burning = np.ma.getdata(surface) <= 0
        return bool(np.any(is_burning & ~np.ma.getmaskarray(surface)))

    def _compute_regression_distance(
        self, initial_burning_surface: np.ma.MaskedArray
    ) -> np.ndarray:
        """Return the distance from the initial burning surface [normalized web]."""
        skfmm = extras.require("skfmm", extras.FMM)
        distance = skfmm.distance(
            initial_burning_surface, dx=self.get_radial_grid_spacing()
        )
        return distance * (2.0 / self.outer_diameter)

    def get_web_thickness(self) -> float:
        """
        Return the maximum web thickness of the grain [m].

        Derived from the distance map as the largest normalized distance,
        converted back into real units.
        """
        if self.web_thickness is None:
            self.web_thickness = float(
                self.denormalize(float(np.amax(self.get_regression_map())))
            )
        return float(self.web_thickness)

    def get_face_map(self, web_distance: float) -> np.typing.NDArray[np.int64]:
        """
        Returns a matrix representing the grain face based on the given web distance.

        The returned array can contain:
        -1 for masked or invalid points,
        0 for points below the threshold,
        1 for points above the threshold.

        Args:
            web_distance: The distance traveled into the grain web.

        Returns:
            A NumPy array with -1, 0, or 1 indicating the grain face at the specified
            web distance.
        """
        web_distance_normalized = self.normalize(web_distance)
        regression_map = self.get_regression_map()
        excluded_mask = np.ma.getmaskarray(regression_map)

        # Create a masked array, where excluded cells are masked out
        occupancy_state = np.ma.MaskedArray(
            (regression_map > web_distance_normalized).astype(np.int64),
            mask=excluded_mask,
        )

        # Fill masked entries with -1, valid/true entries remain 1 or 0
        return occupancy_state.filled(-1)

    def _get_solid_mask(self, web_distance: float) -> NDArray[np.bool_]:
        """
        Boolean mask of solid cells at a web distance.

        Memoized per web distance, since it is used for volume, center of gravity
        and moment of inertia calculations.
        """
        if self._solid_mask is None or self._solid_mask_web != web_distance:
            regression_map = self.get_regression_map()
            web_distance_normalized = self.normalize(web_distance)
            excluded_mask = np.ma.getmaskarray(regression_map)
            self._solid_mask = (
                np.ma.getdata(regression_map) > web_distance_normalized
            ) & ~excluded_mask
            self._solid_mask_web = web_distance
        return self._solid_mask

    def _get_solid_indices(self, web_distance: float) -> tuple[NDArray[np.int_], ...]:
        """Indices of solid cells, memoized."""
        if self._solid_indices is None or self._solid_indices_web != web_distance:
            self._solid_indices = np.where(self._get_solid_mask(web_distance))
            self._solid_indices_web = web_distance
        return self._solid_indices

    @abstractmethod
    def get_contours(
        self, web_distance: float, *args: Any, **kwargs: Any
    ) -> list[NDArray[np.float64]]:
        """
        Return the contours of the regression map for a given web distance.

        Must be implemented by a subclass to compute the contour data based on
        the given web distance and any additional parameters.

        Args:
            web_distance: Depth of regression into the grain web [m].
            *args: Additional positional arguments.
            **kwargs: Additional keyword arguments.

        Returns:
            An array representing the computed contours of the grain regression.
        """
        pass

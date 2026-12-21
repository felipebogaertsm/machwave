from abc import ABC, abstractmethod
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import distance_transform_edt

import machwave.common.extras as extras
import machwave.models.grain as grain
import machwave.models.grain.segment as grain_segment

MINIMUM_WEB_RESOLUTION = 1


def extrapolate_past_wall(
    regression_values: NDArray[np.float64],
    excluded_mask: NDArray[np.bool_],
    grid_spacing: tuple[float, ...],
) -> NDArray[np.float64]:
    """Continue the regression slope past the wall so no iso level lands on it."""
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

    minimum_grid_resolution: int

    def __init__(
        self,
        length: float,
        outer_diameter: float,
        grid_resolution: int,
        web_resolution: int,
        inhibited_surfaces: grain_segment.InhibitedSurfaces | None = None,
        density_ratio: float = 1.0,
    ) -> None:
        """
        Initialize an FMM grain segment.

        Args:
            length: Segment length [m].
            outer_diameter: Outer diameter [m].
            grid_resolution: Grid nodes per axis of the cross-section.
            web_resolution: Web levels sampled for the burn area table, and for the
                face area table in 2D. On a coarse grid, levels beyond one per node
                spacing of web add time without accuracy.
            inhibited_surfaces: Surfaces inhibited from burning.
            density_ratio: Ratio of real to ideal propellant density.

        Raises:
            GrainGeometryError: If the segment geometry is invalid.
            MissingOptionalDependencyError: If the `fmm` extra is not installed.
        """
        extras.require("skfmm", extras.FMM)
        extras.require("skimage.measure", extras.FMM)

        self.grid_resolution = grid_resolution
        self.web_resolution = web_resolution

        # Cache variables:
        self.coordinate_grids = None
        self.outer_diameter_mask = None
        self._casing_distance = None
        self.masked_face = None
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
            GrainGeometryError: If the grid or web resolution is below its minimum.
        """
        super().validate()

        if not self.grid_resolution >= self.minimum_grid_resolution:
            raise grain.GrainGeometryError(
                f"Grid resolution must be at least {self.minimum_grid_resolution}, "
                f"got {self.grid_resolution}"
            )
        if not self.web_resolution >= MINIMUM_WEB_RESOLUTION:
            raise grain.GrainGeometryError(
                f"Web resolution must be at least {MINIMUM_WEB_RESOLUTION}, "
                f"got {self.web_resolution}"
            )

    @abstractmethod
    def get_coordinate_grids(self) -> tuple:
        """Return the coordinate grids for the grain, one per spatial axis."""
        pass

    @abstractmethod
    def get_outer_diameter_mask(self) -> np.ndarray:
        """Return a boolean mask of cells outside the outer-diameter boundary."""
        pass

    @abstractmethod
    def get_port_wall_distance(self) -> NDArray[np.float64]:
        """
        Return the signed distance from each grid node to the port wall.

        The regression keeps this distance within a node spacing of the wall, so it
        must be exact there. Ports may be joined with their pointwise minimum, which
        is exact in the propellant. Describe the port alone: the segment clips it at
        the casing and applies the inhibited surfaces.

        Returns:
            Signed distance on the coordinate grids, negative in the port and
            positive in the propellant [fraction of the outer radius].
        """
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

    def _get_casing_distance(self) -> NDArray[np.float64]:
        """Return the signed distance to the casing, positive outside it."""
        if self._casing_distance is None:
            map_x, map_y = self.get_coordinate_grids()[:2]
            self._casing_distance = np.hypot(map_x, map_y) - 1.0
        return self._casing_distance

    def _clip_port_at_casing(
        self, port_wall_distance: NDArray[np.float64]
    ) -> NDArray[np.float64]:
        """Return the port wall distance with the port cut off at the casing."""
        return np.maximum(port_wall_distance, self._get_casing_distance())

    def _inhibit_port_wall_distance(
        self, port_wall_distance: NDArray[np.float64]
    ) -> np.ma.MaskedArray:
        """
        Return the field the regression starts from, masked where it cannot burn.

        An exposed casing adds the propellant outer surface to the burning surface, and
        the nodes outside the casing stay unmasked until the distance is solved. An
        inhibited surface is masked. Past an inhibited casing, the port nodes within a
        node spacing, and the nodes on the casing, keep the port wall distance until the
        distance is solved, so a port wall meeting the casing at a shallow angle is not
        cut short.

        Args:
            port_wall_distance: Signed distance to the port wall, negative in the
                port [fraction of the outer radius].

        Returns:
            Signed field whose zero level is the initial burning surface.
        """
        clipped_port_wall_distance = self._clip_port_at_casing(port_wall_distance)
        if self.inhibited_surfaces.outer_surface:
            outside_casing = self.get_outer_diameter_mask()
            casing_distance = self._get_casing_distance()
            is_kept_past_casing = (
                outside_casing
                & (casing_distance < self.normalize(self.get_radial_grid_spacing()))
                & ((port_wall_distance < 0.0) | (casing_distance <= 0.0))
            )
            burning_surface_distance = np.where(
                is_kept_past_casing, port_wall_distance, clipped_port_wall_distance
            )
            excluded_mask = outside_casing & ~is_kept_past_casing
            port_side_distance = burning_surface_distance
        else:
            burning_surface_distance = np.minimum(
                clipped_port_wall_distance, -self._get_casing_distance()
            )
            excluded_mask = np.zeros(burning_surface_distance.shape, dtype=bool)
            port_side_distance = clipped_port_wall_distance

        if self.inhibited_surfaces.inner_surface:
            excluded_mask |= port_side_distance <= 0.0

        return np.ma.MaskedArray(burning_surface_distance, excluded_mask)

    def get_masked_face(self) -> np.ma.MaskedArray:
        """Return the field the regression starts from, masked where it cannot burn."""
        if self.masked_face is None:
            self.masked_face = self._inhibit_port_wall_distance(
                self.get_port_wall_distance()
            )
        return self.masked_face

    @property
    def has_cross_section_regression(self) -> bool:
        """Return whether the cross-section has any burning surface."""
        masked_face = self.get_masked_face()
        unmasked = ~np.ma.getmaskarray(masked_face)
        return bool(np.any(masked_face.data[np.asarray(unmasked, dtype=bool)] <= 0))

    def _compute_regression_distance(self, masked_face: np.ndarray) -> np.ndarray:
        """Return the regression distance from the burning surface [normalized web]."""
        skfmm = extras.require("skfmm", extras.FMM)
        distance = skfmm.distance(masked_face, dx=self.get_radial_grid_spacing())
        return distance * (2.0 / self.outer_diameter)

    def get_regression_map(self):
        """
        Return the distance map for grain regression.

        Uses the fast marching method (scikit-fmm) on the masked face. Each
        value is the distance from the initial face along the cross-section.
        With no burning surface (end burner), returns a static map set to the
        axial burnout web, so the grain regresses along its length, not a cell.
        """
        if self.regression_map is None:
            masked_face = self.get_masked_face()

            if self.has_cross_section_regression:
                regression_distance = self._compute_regression_distance(masked_face)
                self.regression_map = np.ma.MaskedArray(
                    regression_distance,
                    np.ma.getmaskarray(regression_distance)
                    | self.get_outer_diameter_mask(),
                )
            else:
                # End burner: web = length split across exposed ends. Fill the
                # whole array with one constant (not 0 outside the mask) so the
                # perimeter tracer finds no spurious contour.
                exposed_end_count = (not self.inhibited_surfaces.upper_end) + (
                    not self.inhibited_surfaces.lower_end
                )
                normalized_axial_web_distance = (
                    self.normalize(self.length / exposed_end_count)
                    if exposed_end_count
                    else 0.0
                )
                self.regression_map = np.ma.MaskedArray(
                    np.full(masked_face.shape, normalized_axial_web_distance),
                    mask=np.ma.getmaskarray(masked_face),
                )
        return self.regression_map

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

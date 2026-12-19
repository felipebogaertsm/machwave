"""
Signed distance fields of plane shapes and solids of revolution.

Negative inside and positive outside.

References:
    Osher, S. and Fedkiw, R. (2003). Level Set Methods and Dynamic Implicit Surfaces.
    Springer. Chapter 2.

    Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods (2nd ed.).
    Cambridge University Press. Sec. 6.9 (p. 72), the signed distance to the front
    as the initial level set function, needed accurately only near the front.
"""

import numpy as np
import numpy.typing as npt


def _get_line_segment_distance(
    x: npt.NDArray[np.float64],
    y: npt.NDArray[np.float64],
    start: tuple[float, float],
    end: tuple[float, float],
) -> npt.NDArray[np.float64]:
    """
    Return the distance from each point to the nearest point of a line segment.

    Args:
        x: Abscissa of each point.
        y: Ordinate of each point.
        start: First end of the segment, as `(x, y)`.
        end: Second end of the segment, as `(x, y)`.

    Returns:
        Distance, zero on the line segment.
    """
    segment_x = end[0] - start[0]
    segment_y = end[1] - start[1]
    squared_length = segment_x**2 + segment_y**2
    if squared_length == 0.0:
        return np.hypot(x - start[0], y - start[1])

    fraction = np.clip(
        ((x - start[0]) * segment_x + (y - start[1]) * segment_y) / squared_length,
        0.0,
        1.0,
    )
    return np.hypot(
        x - start[0] - fraction * segment_x, y - start[1] - fraction * segment_y
    )


def get_circle(
    x: npt.NDArray[np.float64],
    y: npt.NDArray[np.float64],
    center: tuple[float, float],
    radius: float,
) -> npt.NDArray[np.float64]:
    """
    Return the signed distance to a circle.

    Args:
        x: Abscissa of each point.
        y: Ordinate of each point.
        center: Center of the circle, as `(x, y)`.
        radius: Radius of the circle.

    Returns:
        Signed distance, negative inside the circle.
    """
    return np.hypot(x - center[0], y - center[1]) - radius


def get_polygon(
    x: npt.NDArray[np.float64],
    y: npt.NDArray[np.float64],
    vertices: npt.ArrayLike,
) -> npt.NDArray[np.float64]:
    """
    Return the exact signed distance to a simple polygon.

    The magnitude is the distance to the nearest edge, and the sign comes from the
    even-odd crossing rule.

    Args:
        x: Abscissa of each point.
        y: Ordinate of each point.
        vertices: Polygon vertices in order, shape `(N, 2)`. The first vertex may be
            repeated at the end.

    Returns:
        Signed distance, negative inside the polygon.
    """
    vertices = np.asarray(vertices, dtype=np.float64)
    distance = np.full(np.shape(x), np.inf)
    is_inside = np.zeros(np.shape(x), dtype=bool)
    for start, end in zip(vertices, np.roll(vertices, -1, axis=0)):
        distance = np.minimum(
            distance,
            _get_line_segment_distance(x, y, (start[0], start[1]), (end[0], end[1])),
        )
        straddles_edge = (start[1] > y) != (end[1] > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            crossing_x = start[0] + (y - start[1]) * (end[0] - start[0]) / (
                end[1] - start[1]
            )
        is_inside ^= straddles_edge & (x < crossing_x)
    return np.where(is_inside, -distance, distance)


def get_solid_of_revolution(
    x: npt.NDArray[np.float64],
    y: npt.NDArray[np.float64],
    z: npt.NDArray[np.float64],
    meridian_section: npt.ArrayLike,
) -> npt.NDArray[np.float64]:
    """
    Return the exact signed distance to a solid of revolution about the z axis.

    The nearest point of a surface of revolution lies in the same meridian half-plane,
    so the distance is the signed distance to the meridian section, evaluated at the
    distance from the axis. The section is mirrored about the axis, so the axis is not
    read as a wall.

    Args:
        x: First cross-section coordinate of each point.
        y: Second cross-section coordinate of each point.
        z: Axial coordinate of each point.
        meridian_section: Outline of the section in one meridian half-plane, as
            `(radius, z)` vertices with non-negative radius, shape `(N, 2)`. It starts
            and ends on the axis.

    Returns:
        Signed distance, negative inside the solid.
    """
    half_section = np.asarray(meridian_section, dtype=np.float64)
    mirrored_half = half_section[-2:0:-1] * np.array([-1.0, 1.0])
    return get_polygon(np.hypot(x, y), z, np.vstack((half_section, mirrored_half)))


def get_annular_sector(
    x: npt.NDArray[np.float64],
    y: npt.NDArray[np.float64],
    inner_radius: float,
    outer_radius: float,
    center_angle: float,
    half_angle: float,
) -> npt.NDArray[np.float64]:
    """
    Return the exact signed distance to an annular sector centered on the origin.

    An annular sector is a slice of a ring: the points between `inner_radius` and
    `outer_radius` whose angle is within `half_angle` of `center_angle`.

    Args:
        x: Abscissa of each point.
        y: Ordinate of each point.
        inner_radius: Radius where the slice starts.
        outer_radius: Radius where the slice ends.
        center_angle: Angle of the line through the middle of the slice [rad].
        half_angle: Half the angle the slice spans, less than pi [rad]. At pi the slice
            would be a full ring cut along one radius.

    Returns:
        Signed distance, negative inside the slice.
    """
    along_bisector = x * np.cos(center_angle) + y * np.sin(center_angle)
    across_bisector = np.abs(-x * np.sin(center_angle) + y * np.cos(center_angle))
    radius = np.hypot(along_bisector, across_bisector)
    is_within_angle = np.arctan2(across_bisector, along_bisector) <= half_angle

    edge_direction = (np.cos(half_angle), np.sin(half_angle))
    inner_corner = (inner_radius * edge_direction[0], inner_radius * edge_direction[1])
    outer_corner = (outer_radius * edge_direction[0], outer_radius * edge_direction[1])
    distance_to_inner_corner = np.hypot(
        along_bisector - inner_corner[0], across_bisector - inner_corner[1]
    )
    distance_to_outer_corner = np.hypot(
        along_bisector - outer_corner[0], across_bisector - outer_corner[1]
    )
    distance = np.minimum.reduce(
        [
            np.where(
                is_within_angle,
                np.abs(radius - inner_radius),
                distance_to_inner_corner,
            ),
            np.where(
                is_within_angle,
                np.abs(radius - outer_radius),
                distance_to_outer_corner,
            ),
            _get_line_segment_distance(
                along_bisector, across_bisector, inner_corner, outer_corner
            ),
        ]
    )
    is_inside = is_within_angle & (radius > inner_radius) & (radius < outer_radius)
    return np.where(is_inside, -distance, distance)


def get_union(*fields: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """
    Return a field whose negative region is the union of the shapes.

    Exact outside every shape. Inside, the sign is exact and the magnitude is a lower
    bound.

    Args:
        *fields: Signed distance fields of one shape.

    Returns:
        Pointwise minimum of the fields.
    """
    return np.minimum.reduce(fields)


def get_intersection(*fields: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """
    Return a field whose negative region is the intersection of the shapes.

    Exact inside every shape. Outside, the sign is exact and the magnitude is a lower
    bound.

    Args:
        *fields: Signed distance fields of one shape.

    Returns:
        Pointwise maximum of the fields.
    """
    return np.maximum.reduce(fields)

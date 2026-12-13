import numpy as np
import numpy.typing as npt


def get_circle_area(diameter: float) -> float:
    """
    Returns the area of a circle based on the circle's diameter.

    Args:
        diameter: The diameter of the circle.

    Returns:
        float: The area of the circle.
    """
    return np.pi * 0.25 * diameter**2


def get_cylinder_surface_area(length: float, diameter: float) -> float:
    """
    Returns the surface area of a cylinder.

    Args:
        length: The length of the cylinder.
        diameter: The diameter of the cylinder.

    Returns:
        float: The surface area of the cylinder.
    """
    return np.pi * length * diameter


def get_polygon_signed_area(vertices: npt.ArrayLike) -> float:
    """
    Return the signed area of a closed polygon by the shoelace formula.

    The area is positive when the vertices go counterclockwise and negative when they go
    clockwise. Adding up the areas of an outline and of a hole inside it, traced in
    opposite directions, gives the area between them.

    Args:
        vertices: Vertices in order around the polygon, one `(x, y)` row each. The first
            vertex may be repeated at the end.

    Returns:
        Area of the polygon, negative when the vertices go clockwise.

    Examples:
        A large 4x4 square outline traced counterclockwise, with a 2x2 square traced
        clockwise:

        >>> outline = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
        >>> hole = [(1.0, 1.0), (1.0, 3.0), (3.0, 3.0), (3.0, 1.0)]
        >>> get_polygon_signed_area(outline)
        16.0
        >>> get_polygon_signed_area(hole)
        -4.0
        >>> get_polygon_signed_area(outline) + get_polygon_signed_area(hole)
        12.0
    """
    vertices = np.asarray(vertices, dtype=np.float64)
    x, y = vertices[:, 0], vertices[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))

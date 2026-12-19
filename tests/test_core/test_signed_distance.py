import math

import numpy as np
import pytest

import machwave.core.signed_distance as signed_distance

UNIT_SQUARE = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]


def _evaluate(function, points, *args):
    points = np.asarray(points, dtype=np.float64)
    return function(points[:, 0], points[:, 1], *args)


def test_circle_is_the_distance_to_its_rim():
    field = _evaluate(
        signed_distance.get_circle,
        [(1.0, 2.0), (4.0, 6.0), (1.0, 4.0)],
        (1.0, 2.0),
        2.0,
    )

    assert field == pytest.approx([-2.0, 3.0, 0.0])


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((0.5, 0.5), -0.5),
        ((0.25, 0.5), -0.25),
        ((2.0, 0.5), 1.0),
        ((2.0, 2.0), math.sqrt(2.0)),
        ((1.0, 0.5), 0.0),
    ],
)
def test_polygon_is_negative_inside_and_exact_on_both_sides(point, expected):
    field = _evaluate(signed_distance.get_polygon, [point], UNIT_SQUARE)

    assert field == pytest.approx([expected])


def test_polygon_with_a_repeated_vertex_is_unchanged():
    points = [(0.5, 0.5), (2.0, 0.5), (2.0, 2.0)]

    with_repeat = _evaluate(
        signed_distance.get_polygon, points, [*UNIT_SQUARE, UNIT_SQUARE[0]]
    )
    without_repeat = _evaluate(signed_distance.get_polygon, points, UNIT_SQUARE)

    assert with_repeat == pytest.approx(without_repeat)


def test_polygon_sign_does_not_depend_on_the_winding():
    points = [(0.5, 0.5), (2.0, 2.0)]

    clockwise = _evaluate(signed_distance.get_polygon, points, UNIT_SQUARE[::-1])
    counterclockwise = _evaluate(signed_distance.get_polygon, points, UNIT_SQUARE)

    assert clockwise == pytest.approx(counterclockwise)


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((1.5, 0.0), -0.5),
        ((1.2, 0.0), -0.2),
        ((3.0, 0.0), 1.0),
        ((0.5, 0.0), 0.5),
        ((0.0, 0.0), 1.0),
        ((-1.5, 0.0), math.hypot(1.5 + 1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0))),
        ((0.0, 1.5), 1.5 / math.sqrt(2.0)),
    ],
)
def test_annular_sector_matches_hand_computed_distances(point, expected):
    field = _evaluate(
        signed_distance.get_annular_sector, [point], 1.0, 2.0, 0.0, math.pi / 4
    )

    assert field == pytest.approx([expected])


def test_annular_sector_rotates_with_its_center_angle():
    field = _evaluate(
        signed_distance.get_annular_sector,
        [(0.0, 1.5), (0.0, -1.5), (1.5, 0.0)],
        1.0,
        2.0,
        math.pi / 2,
        math.pi / 4,
    )

    assert field == pytest.approx(
        [
            -0.5,
            math.hypot(1.5 + 1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0)),
            1.5 / math.sqrt(2.0),
        ]
    )


def test_union_and_intersection_take_the_minimum_and_maximum():
    first = np.array([-1.0, 2.0, 0.5])
    second = np.array([0.5, -3.0, 0.25])

    assert signed_distance.get_union(first, second) == pytest.approx([-1.0, -3.0, 0.25])
    assert signed_distance.get_intersection(first, second) == pytest.approx(
        [0.5, 2.0, 0.5]
    )


# frustum of radius 1 at z = 0 and 0.5 at z = 1, its slanted side on 2r + z = 2
FRUSTUM_MERIDIAN_SECTION = [(0.0, 0.0), (1.0, 0.0), (0.5, 1.0), (0.0, 1.0)]
DIAGONAL = 1.0 / math.sqrt(2.0)


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((0.0, 0.0, 0.5), -0.5),
        ((0.1, 0.0, 0.5), -0.5),
        ((0.6, 0.0, 0.5), -0.3 / math.sqrt(5.0)),
        ((0.6 * DIAGONAL, -0.6 * DIAGONAL, 0.5), -0.3 / math.sqrt(5.0)),
        ((0.0, 2.0, 0.5), 2.5 / math.sqrt(5.0)),
        ((0.0, 0.0, 2.0), 1.0),
        ((0.0, 0.5, -0.25), 0.25),
        ((-2.0, 0.0, -1.0), math.sqrt(2.0)),
        ((0.75 * DIAGONAL, 0.75 * DIAGONAL, 0.5), 0.0),
    ],
)
def test_solid_of_revolution_is_the_exact_distance_to_a_frustum(point, expected):
    x, y, z = (np.array([coordinate]) for coordinate in point)

    field = signed_distance.get_solid_of_revolution(x, y, z, FRUSTUM_MERIDIAN_SECTION)

    assert field == pytest.approx([expected], abs=1e-15)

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
    ("point", "distance"),
    [((1.0, 2.0), 2.0), ((-3.0, 0.0), 3.0), ((5.0, -4.0), 5.0), ((2.0, 0.0), 0.0)],
)
def test_segment_distance_reaches_the_nearest_end_or_the_interior(point, distance):
    field = _evaluate(
        signed_distance.get_segment_distance, [point], (0.0, 0.0), (2.0, 0.0)
    )

    assert field == pytest.approx([distance])


def test_segment_of_zero_length_is_a_point():
    field = _evaluate(
        signed_distance.get_segment_distance, [(3.0, 4.0)], (0.0, 0.0), (0.0, 0.0)
    )

    assert field == pytest.approx([5.0])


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

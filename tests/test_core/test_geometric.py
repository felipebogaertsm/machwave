import pytest

import machwave.core.geometric as geometric


def test_get_circle_area():
    # Test case: Circle with diameter 4
    diameter = 4
    expected_area = 12.56637
    assert pytest.approx(geometric.get_circle_area(diameter), rel=1e-4) == expected_area


def test_get_cylinder_surface_area():
    # Test case: Cylinder with length 5 and diameter 2
    length = 5
    diameter = 2
    expected_area = 31.4159265359
    assert (
        pytest.approx(geometric.get_cylinder_surface_area(length, diameter), rel=1e-4)
        == expected_area
    )


def test_polygon_signed_area_is_positive_counterclockwise():
    rectangle = [(0.0, 0.0), (3.0, 0.0), (3.0, 2.0), (0.0, 2.0)]

    assert geometric.get_polygon_signed_area(rectangle) == pytest.approx(6.0)
    assert geometric.get_polygon_signed_area(rectangle[::-1]) == pytest.approx(-6.0)
    assert geometric.get_polygon_signed_area(
        [*rectangle, rectangle[0]]
    ) == pytest.approx(6.0)


@pytest.mark.parametrize(
    ("inside_point", "outside_point", "expected_crossing"),
    [
        ((0.0, 0.0), (2.0, 0.0), (1.0, 0.0)),
        ((0.5, 0.0), (0.5, 3.0), (0.5, 0.8660254037844386)),
        ((-0.2, -0.2), (-2.0, -2.0), (-0.7071067811865476, -0.7071067811865476)),
    ],
)
def test_segment_circle_crossing_lies_on_the_circle(
    inside_point, outside_point, expected_crossing
):
    crossing = geometric.get_segment_circle_crossing(
        inside_point, outside_point, (0.0, 0.0), 1.0
    )

    assert crossing == pytest.approx(expected_crossing)


def test_segment_circle_crossing_uses_the_circle_center():
    crossing = geometric.get_segment_circle_crossing(
        (3.0, 2.0), (3.0, 5.0), (3.0, 2.0), 2.0
    )

    assert crossing == pytest.approx((3.0, 4.0))

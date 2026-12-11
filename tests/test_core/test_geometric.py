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

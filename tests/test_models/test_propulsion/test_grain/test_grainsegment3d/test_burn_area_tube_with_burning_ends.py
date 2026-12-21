"""The burn area of a tube with burning ends follows the closed form up to burnout.

The bore grows and the ends recede by the same web, so the burn area is
pi * (d + 2w) * (L - 2w) + 2 * pi / 4 * (D^2 - (d + 2w)^2).
"""

import numpy as np
import pytest

import machwave.models.grain.segment as grain_segment
from tests.factories import ConicalGrainSegmentFactory

LENGTH = 0.08
OUTER_DIAMETER = 0.1
CORE_DIAMETER = 0.04
GRID_RESOLUTION = 101
SAMPLE_COUNT = 400

ENDS_EXPOSED = grain_segment.InhibitedSurfaces(
    outer_surface=True, upper_end=False, lower_end=False
)

# measured +1.30% in the last cell before burnout, from the distance solve at the casing
OVERSHOOT_TOLERANCE = 0.015
# measured +0.02% at 200 web levels, marching cubes round-off
UNDERSHOOT_TOLERANCE = 0.005
ODD_GRID_RESOLUTIONS = (51, 101, 151)
EVEN_GRID_RESOLUTIONS = (50, 100, 150)
# measured 0.84 and 1.07 on odd grids, 0.88 and 0.97 on even grids
MIN_OBSERVED_ORDER = 0.7
MIN_ORDER_STUDY_GRID_RESOLUTION = 50


def _closed_form_burn_area(web_distance):
    port_diameter = CORE_DIAMETER + 2 * web_distance
    burning_length = LENGTH - 2 * web_distance
    end_face_area = np.pi / 4 * (OUTER_DIAMETER**2 - port_diameter**2)
    return np.pi * port_diameter * burning_length + 2 * end_face_area


def _build_tube(grid_resolution):
    return ConicalGrainSegmentFactory.build(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        upper_core_diameter=CORE_DIAMETER,
        lower_core_diameter=CORE_DIAMETER,
        inhibited_surfaces=ENDS_EXPOSED,
        grid_resolution=grid_resolution,
        minimum_grid_resolution=MIN_ORDER_STUDY_GRID_RESOLUTION,
    )


def _get_relative_errors_before_burnout(tube, burnout_web_distance):
    cell = tube.get_radial_grid_spacing()
    web_distances = np.linspace(0.0, burnout_web_distance - cell, SAMPLE_COUNT)
    return np.array(
        [
            tube.get_burn_area(float(web_distance))
            / _closed_form_burn_area(web_distance)
            - 1
            for web_distance in web_distances
        ]
    )


@pytest.fixture(scope="module")
def segment():
    return _build_tube(GRID_RESOLUTION)


@pytest.fixture(scope="module")
def burnout_web_distance():
    return (OUTER_DIAMETER - CORE_DIAMETER) / 2


def test_burn_area_follows_the_closed_form_up_to_one_cell_before_burnout(
    segment, burnout_web_distance
):
    relative_errors = _get_relative_errors_before_burnout(segment, burnout_web_distance)

    assert relative_errors.max() < OVERSHOOT_TOLERANCE
    assert relative_errors.min() > -UNDERSHOOT_TOLERANCE


def test_burn_area_is_zero_from_one_cell_past_burnout(segment, burnout_web_distance):
    cell = segment.get_radial_grid_spacing()
    web_distances = np.linspace(
        burnout_web_distance + cell, burnout_web_distance + 5 * cell, SAMPLE_COUNT
    )

    assert all(
        segment.get_burn_area(float(web_distance)) == 0.0
        for web_distance in web_distances
    )


@pytest.mark.parametrize(
    "grid_resolutions",
    [
        pytest.param(ODD_GRID_RESOLUTIONS, id="odd"),
        pytest.param(EVEN_GRID_RESOLUTIONS, id="even"),
    ],
)
def test_burn_area_error_before_burnout_converges_at_first_order(
    grid_resolutions, burnout_web_distance
):
    tubes = [_build_tube(resolution) for resolution in grid_resolutions]
    worst_errors = np.array(
        [
            np.abs(
                _get_relative_errors_before_burnout(tube, burnout_web_distance)
            ).max()
            for tube in tubes
        ]
    )
    cells = np.array([tube.get_radial_grid_spacing() for tube in tubes])

    observed_orders = np.log(worst_errors[:-1] / worst_errors[1:]) / np.log(
        cells[:-1] / cells[1:]
    )

    assert np.all(observed_orders > MIN_OBSERVED_ORDER)

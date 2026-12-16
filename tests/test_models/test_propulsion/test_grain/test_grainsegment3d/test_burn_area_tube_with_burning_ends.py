"""The burn area of a tube with burning ends follows the closed form up to burnout.

The bore grows and the ends recede by the same web, so the burn area is
pi * (d + 2w) * (L - 2w) + 2 * pi / 4 * (D^2 - (d + 2w)^2).
"""

import numpy as np
import pytest

import machwave.models.grain.base as grain_base
from tests.factories import ConicalGrainSegmentFactory

LENGTH = 0.08
OUTER_DIAMETER = 0.1
CORE_DIAMETER = 0.04
GRID_RESOLUTION = 101
SAMPLE_COUNT = 400

ENDS_EXPOSED = grain_base.InhibitedSurfaces(
    outer_surface=True, upper_end=False, lower_end=False
)

# measured +1.15% at 200 web levels, from the 1 mm grid at the casing
OVERSHOOT_TOLERANCE = 0.02
# measured -0.01% at 200 web levels and -0.20% at 320, marching cubes round-off
UNDERSHOOT_TOLERANCE = 0.005


def _closed_form_burn_area(web_distance):
    port_diameter = CORE_DIAMETER + 2 * web_distance
    burning_length = LENGTH - 2 * web_distance
    end_face_area = np.pi / 4 * (OUTER_DIAMETER**2 - port_diameter**2)
    return np.pi * port_diameter * burning_length + 2 * end_face_area


@pytest.fixture(scope="module")
def segment():
    return ConicalGrainSegmentFactory.build(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        upper_core_diameter=CORE_DIAMETER,
        lower_core_diameter=CORE_DIAMETER,
        inhibited_surfaces=ENDS_EXPOSED,
        grid_resolution=GRID_RESOLUTION,
    )


@pytest.fixture(scope="module")
def burnout_web_distance():
    return (OUTER_DIAMETER - CORE_DIAMETER) / 2


def test_burn_area_follows_the_closed_form_up_to_one_cell_before_burnout(
    segment, burnout_web_distance
):
    cell = segment.get_radial_grid_spacing()
    web_distances = np.linspace(0.0, burnout_web_distance - cell, SAMPLE_COUNT)

    relative_errors = np.array(
        [
            segment.get_burn_area(float(web_distance))
            / _closed_form_burn_area(web_distance)
            - 1
            for web_distance in web_distances
        ]
    )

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

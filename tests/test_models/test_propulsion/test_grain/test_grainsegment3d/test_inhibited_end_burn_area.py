"""An inhibited end face does not burn, but the bore burns all the way up to it.

A constant-bore tube with both ends inhibited burns over its whole length, so its
burn area is pi * port_diameter * length until burnout.
"""

import numpy as np
import pytest

from machwave.models.grain.base import InhibitedSurfaces
from tests.factories import ConicalGrainSegmentFactory

OUTER_DIAMETER = 0.1
CORE_DIAMETER = 0.04
LENGTH = 0.1
WEB_DISTANCE = 0.01
PORT_DIAMETER = CORE_DIAMETER + 2 * WEB_DISTANCE

BOTH_ENDS_INHIBITED = InhibitedSurfaces(
    outer_surface=True, upper_end=True, lower_end=True
)
AFT_END_EXPOSED = InhibitedSurfaces(outer_surface=True, upper_end=True, lower_end=False)

# marching cubes facets the bore 0.4% large at grid resolution 100
BORE_AREA_TOLERANCE = 0.005
# end face area is CAD-validated to 1%
END_FACE_AREA_TOLERANCE = 0.01


def _constant_bore_segment(length, inhibited_surfaces):
    return ConicalGrainSegmentFactory.build(
        length=length,
        outer_diameter=OUTER_DIAMETER,
        upper_core_diameter=CORE_DIAMETER,
        lower_core_diameter=CORE_DIAMETER,
        inhibited_surfaces=inhibited_surfaces,
    )


def test_bore_burns_over_the_whole_length_between_inhibited_ends():
    short = _constant_bore_segment(LENGTH, BOTH_ENDS_INHIBITED)
    long = _constant_bore_segment(2 * LENGTH, BOTH_ENDS_INHIBITED)
    short_area = short.get_burn_area(WEB_DISTANCE)
    area_per_length = (long.get_burn_area(WEB_DISTANCE) - short_area) / LENGTH

    burning_length = short_area / area_per_length

    assert burning_length == pytest.approx(
        LENGTH, abs=0.1 * short.get_axial_grid_spacing()
    )


def test_burn_area_between_inhibited_ends_matches_the_bore():
    segment = _constant_bore_segment(LENGTH, BOTH_ENDS_INHIBITED)

    expected = np.pi * PORT_DIAMETER * LENGTH

    assert segment.get_burn_area(WEB_DISTANCE) == pytest.approx(
        expected, rel=BORE_AREA_TOLERANCE
    )


def test_exposing_one_end_adds_its_face_and_burns_back_the_bore():
    inhibited = _constant_bore_segment(LENGTH, BOTH_ENDS_INHIBITED)
    exposed = _constant_bore_segment(LENGTH, AFT_END_EXPOSED)

    end_face_area = np.pi / 4 * (OUTER_DIAMETER**2 - PORT_DIAMETER**2)
    burnt_back_bore_area = np.pi * PORT_DIAMETER * WEB_DISTANCE
    added_area = exposed.get_burn_area(WEB_DISTANCE) - inhibited.get_burn_area(
        WEB_DISTANCE
    )

    assert added_area == pytest.approx(
        end_face_area - burnt_back_bore_area, rel=END_FACE_AREA_TOLERANCE
    )

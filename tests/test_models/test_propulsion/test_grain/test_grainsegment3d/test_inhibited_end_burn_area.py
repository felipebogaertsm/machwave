"""An inhibited end face does not burn, but the bore burns all the way up to it.

A constant-bore tube with both ends inhibited burns over its whole length, so its
burn area is pi * port_diameter * length until burnout.
"""

import numpy as np
import pytest

from machwave.models.grain.base import InhibitedSurfaces
from tests.factories import ConicalGrainSegmentFactory

LENGTH = 0.02
SHORT_LENGTH = 0.005
WEB_DISTANCE = 0.01

BOTH_ENDS_INHIBITED = InhibitedSurfaces(
    outer_surface=True, upper_end=True, lower_end=True
)
AFT_END_EXPOSED = InhibitedSurfaces(outer_surface=True, upper_end=True, lower_end=False)

# the error under test is a whole slice, the measured residual is round-off
BURNING_LENGTH_TOLERANCE_SLICES = 0.1
# bore area per length measures 0.35% to 0.40% large at every resolution, so no order
BORE_AREA_TOLERANCE = 0.005
# end face area is CAD-validated to 1%
END_FACE_AREA_TOLERANCE = 0.01


def _port_diameter(segment):
    return segment.upper_core_diameter + 2 * WEB_DISTANCE


def _end_face_area(segment):
    return np.pi / 4 * (segment.outer_diameter**2 - _port_diameter(segment) ** 2)


def _build_segment_with_area_per_length(length, inhibited_surfaces, **overrides):
    """A segment, its burn area and the area per length from one twice as long."""
    segment = ConicalGrainSegmentFactory.build(
        length=length, inhibited_surfaces=inhibited_surfaces, **overrides
    )
    double_length_segment = ConicalGrainSegmentFactory.build(
        length=2 * length, inhibited_surfaces=inhibited_surfaces, **overrides
    )
    area = segment.get_burn_area(WEB_DISTANCE)
    area_per_length = (
        double_length_segment.get_burn_area(WEB_DISTANCE) - area
    ) / length
    return segment, area, area_per_length


@pytest.mark.parametrize("grid_resolution", [100, 151, 200])
def test_bore_burns_over_the_whole_length_between_inhibited_ends(grid_resolution):
    segment, area, area_per_length = _build_segment_with_area_per_length(
        SHORT_LENGTH, BOTH_ENDS_INHIBITED, grid_resolution=grid_resolution
    )

    burning_length = area / area_per_length

    assert burning_length == pytest.approx(
        SHORT_LENGTH,
        abs=BURNING_LENGTH_TOLERANCE_SLICES * segment.get_axial_grid_spacing(),
    )


@pytest.mark.parametrize("grid_resolution", [100, 151, 200])
def test_burn_area_between_inhibited_ends_matches_the_bore(grid_resolution):
    segment = ConicalGrainSegmentFactory.build(
        length=SHORT_LENGTH,
        inhibited_surfaces=BOTH_ENDS_INHIBITED,
        grid_resolution=grid_resolution,
    )

    expected = np.pi * _port_diameter(segment) * SHORT_LENGTH

    assert segment.get_burn_area(WEB_DISTANCE) == pytest.approx(
        expected, rel=BORE_AREA_TOLERANCE
    )


@pytest.mark.parametrize("grid_resolution", [100, 151, 200])
def test_exposing_one_end_adds_its_face_and_burns_back_the_bore(grid_resolution):
    inhibited = ConicalGrainSegmentFactory.build(
        length=LENGTH,
        inhibited_surfaces=BOTH_ENDS_INHIBITED,
        grid_resolution=grid_resolution,
    )
    exposed = ConicalGrainSegmentFactory.build(
        length=LENGTH,
        inhibited_surfaces=AFT_END_EXPOSED,
        grid_resolution=grid_resolution,
    )

    burnt_back_bore_area = np.pi * _port_diameter(exposed) * WEB_DISTANCE
    added_area = exposed.get_burn_area(WEB_DISTANCE) - inhibited.get_burn_area(
        WEB_DISTANCE
    )

    assert added_area == pytest.approx(
        _end_face_area(exposed) - burnt_back_bore_area, rel=END_FACE_AREA_TOLERANCE
    )


@pytest.mark.parametrize("grid_resolution", [100, 151, 200])
def test_bore_reaches_the_inhibited_end_when_the_other_end_burns(grid_resolution):
    """The bore area per length comes from two lengths, so its error cancels."""
    segment, area, area_per_length = _build_segment_with_area_per_length(
        LENGTH, AFT_END_EXPOSED, grid_resolution=grid_resolution
    )

    bore_area = area_per_length * (LENGTH - WEB_DISTANCE)

    assert area - bore_area == pytest.approx(
        _end_face_area(segment), rel=END_FACE_AREA_TOLERANCE
    )

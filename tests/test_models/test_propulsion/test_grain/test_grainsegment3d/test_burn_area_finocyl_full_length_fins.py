"""The burn area of a finocyl with full-length fins follows its offset perimeter.

With the ends inhibited the grain burns radially only, so up to casing contact the burn
area is the length times the perimeter of the port offset by the web distance. That
perimeter is the bore arcs between the fins, the offset fin sides, the rounded fin
corners and the fin tips, until neighbouring fins merge and their corners meet on the
bisector between them. It matches a trace on a 4001-node grid within 0.05%.
"""

import numpy as np
import pytest

import machwave.models.grain.segment as grain_segment
from tests.factories import FinocylGrainSegmentFactory

# full-length fins and inhibited ends make the length a scale factor only
LENGTH = 0.05
OUTER_DIAMETER = 0.1016
CORE_DIAMETER = 0.03556
NUMBER_OF_FINS = 6
FIN_LENGTH = 0.0127
FIN_WIDTH = 0.00635
SAMPLE_COUNT = 60

RADIAL_BURNING_ONLY = grain_segment.InhibitedSurfaces(
    outer_surface=True, upper_end=True, lower_end=True
)

GRID_RESOLUTION = 101
# measured -2.74%, against -4.93% from a seed of propellant and port cells
WORST_ERROR_TOLERANCE = 0.038
ORDER_GRID_RESOLUTIONS = (51, 101, 151)
# measured 1.04 between 51 and 101 nodes and 0.63 between 101 and 151
MIN_OBSERVED_ORDER = 0.5
MIN_ORDER_STUDY_GRID_RESOLUTION = 50

CORE_RADIUS = CORE_DIAMETER / 2
FIN_TIP_RADIUS = CORE_RADIUS + FIN_LENGTH
HALF_FIN_WIDTH = FIN_WIDTH / 2
HALF_FIN_PITCH = np.pi / NUMBER_OF_FINS


def _get_offset_perimeter(web_distance):
    offset_half_width = HALF_FIN_WIDTH + web_distance
    offset_core_radius = CORE_RADIUS + web_distance
    half_bore_arc = offset_core_radius * max(
        HALF_FIN_PITCH - np.arcsin(offset_half_width / offset_core_radius), 0.0
    )
    side_meets_neighbour_at = offset_half_width / np.tan(HALF_FIN_PITCH)
    side_start = max(
        np.sqrt(offset_core_radius**2 - offset_half_width**2), side_meets_neighbour_at
    )
    side_length = max(FIN_TIP_RADIUS - side_start, 0.0)

    if side_meets_neighbour_at <= FIN_TIP_RADIUS:
        corner_angle = np.pi / 2
    else:
        bisector = np.array([np.cos(HALF_FIN_PITCH), np.sin(HALF_FIN_PITCH)])
        corner_center = np.array([FIN_TIP_RADIUS, HALF_FIN_WIDTH])
        projection = bisector @ corner_center
        distance_along_bisector = projection + np.sqrt(
            projection**2 - corner_center @ corner_center + web_distance**2
        )
        corner_angle = np.arctan2(
            distance_along_bisector * bisector[1] - HALF_FIN_WIDTH,
            distance_along_bisector * bisector[0] - FIN_TIP_RADIUS,
        )

    return NUMBER_OF_FINS * (
        FIN_WIDTH + 2 * (half_bore_arc + side_length + web_distance * corner_angle)
    )


def _build_finocyl(grid_resolution):
    return FinocylGrainSegmentFactory.build(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        core_diameter=CORE_DIAMETER,
        number_of_fins=NUMBER_OF_FINS,
        fin_length=FIN_LENGTH,
        fin_width=FIN_WIDTH,
        finned_length=LENGTH,
        fin_axial_offset=0.0,
        inhibited_surfaces=RADIAL_BURNING_ONLY,
        grid_resolution=grid_resolution,
        minimum_grid_resolution=MIN_ORDER_STUDY_GRID_RESOLUTION,
    )


def _get_worst_error_before_casing_contact(finocyl):
    casing_contact_web_distance = OUTER_DIAMETER / 2 - np.hypot(
        FIN_TIP_RADIUS, HALF_FIN_WIDTH
    )
    web_distances = np.linspace(0.0, casing_contact_web_distance, SAMPLE_COUNT)[:-1]
    relative_errors = [
        finocyl.get_burn_area(float(web_distance))
        / (LENGTH * _get_offset_perimeter(web_distance))
        - 1
        for web_distance in web_distances
    ]
    return float(np.abs(relative_errors).max())


def test_burn_area_follows_the_offset_perimeter_up_to_casing_contact():
    finocyl = _build_finocyl(GRID_RESOLUTION)

    assert _get_worst_error_before_casing_contact(finocyl) < WORST_ERROR_TOLERANCE


def test_burn_area_error_before_casing_contact_converges():
    finocyls = [_build_finocyl(resolution) for resolution in ORDER_GRID_RESOLUTIONS]
    worst_errors = np.array(
        [_get_worst_error_before_casing_contact(finocyl) for finocyl in finocyls]
    )
    cells = np.array([finocyl.get_radial_grid_spacing() for finocyl in finocyls])

    observed_orders = np.log(worst_errors[:-1] / worst_errors[1:]) / np.log(
        cells[:-1] / cells[1:]
    )

    assert np.all(observed_orders > MIN_OBSERVED_ORDER)

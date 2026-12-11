import numpy as np
import pytest

import machwave.models.grain.geometries as grain_geometries
from machwave.models.grain.base import InhibitedSurfaces
from tests.factories import ConicalGrainSegmentFactory

IDEAL_DENSITY = 1800.0

TUBE_LENGTH = 0.08
TUBE_OUTER_DIAMETER = 0.1
TUBE_CORE_DIAMETER = 0.04
TUBE_GRID_RESOLUTION = 101
TUBE_WEB_THICKNESS = 0.5 * (TUBE_OUTER_DIAMETER - TUBE_CORE_DIAMETER)
# meshed area is within 0.9% of the closed form at 101 nodes
TUBE_BURN_AREA_TOLERANCE = 0.02


@pytest.fixture(scope="module")
def segment():
    return grain_geometries.FinocylGrainSegment(
        length=0.03,
        outer_diameter=0.09,
        core_diameter=0.033,
        number_of_fins=4,
        fin_length=0.022,
        fin_width=0.006,
        finned_length=0.03,
    )


@pytest.fixture(scope="module")
def tube_with_burning_ends():
    return ConicalGrainSegmentFactory.build(
        length=TUBE_LENGTH,
        outer_diameter=TUBE_OUTER_DIAMETER,
        upper_core_diameter=TUBE_CORE_DIAMETER,
        lower_core_diameter=TUBE_CORE_DIAMETER,
        inhibited_surfaces=InhibitedSurfaces(
            outer_surface=True, upper_end=False, lower_end=False
        ),
        grid_resolution=TUBE_GRID_RESOLUTION,
    )


def get_tube_closed_form_burn_area(web_distance):
    """BATES burn area: core surface plus two annular end faces [m^2]."""
    bore_diameter = TUBE_CORE_DIAMETER + 2 * web_distance
    core_area = np.pi * bore_diameter * (TUBE_LENGTH - 2 * web_distance)
    end_face_area = 0.25 * np.pi * (TUBE_OUTER_DIAMETER**2 - bore_diameter**2)
    return core_area + 2 * end_face_area


def test_volume_is_zero_at_and_past_the_web_thickness(segment):
    web_thickness = segment.get_web_thickness()
    for web_distance in (web_thickness, np.nextafter(web_thickness, np.inf)):
        assert segment.get_volume(float(web_distance)) == 0.0


def test_mass_properties_are_defined_wherever_volume_is_positive(segment):
    web_thickness = segment.get_web_thickness()
    for web_distance in np.linspace(0.95 * web_thickness, 1.05 * web_thickness, 41):
        if segment.get_volume(float(web_distance)) > 0.0:
            segment.get_center_of_gravity(float(web_distance))
            segment.get_moment_of_inertia(IDEAL_DENSITY, float(web_distance))


def test_tube_burn_area_follows_closed_form_until_one_cell_before_burnout(
    tube_with_burning_ends,
):
    grid_spacing = tube_with_burning_ends.get_radial_grid_spacing()
    for web_distance in np.linspace(0.0, TUBE_WEB_THICKNESS - grid_spacing, 200):
        assert tube_with_burning_ends.get_burn_area(
            float(web_distance)
        ) == pytest.approx(
            get_tube_closed_form_burn_area(web_distance),
            rel=TUBE_BURN_AREA_TOLERANCE,
        )


def test_tube_has_no_burn_area_one_cell_past_burnout(tube_with_burning_ends):
    grid_spacing = tube_with_burning_ends.get_radial_grid_spacing()
    for web_distance in np.linspace(
        TUBE_WEB_THICKNESS + grid_spacing, TUBE_WEB_THICKNESS + 3 * grid_spacing, 20
    ):
        assert tube_with_burning_ends.get_burn_area(float(web_distance)) == 0.0

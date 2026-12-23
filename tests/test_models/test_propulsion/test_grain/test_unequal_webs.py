"""Mass properties of a grain whose segments burn out at different web distances."""

import numpy as np
import pytest

import machwave.models.grain as grain_models
import machwave.simulation as machwave_simulation
from tests.factories import FinocylGrainSegmentFactory, StarGrainSegmentFactory
from tests.test_simulations import motor_builders

IDEAL_DENSITY = 1750.0
SPACING = 0.005


def build_star_segments():
    thick_web, thin_web = (
        StarGrainSegmentFactory.build(
            length=0.15,
            outer_diameter=0.085,
            point_length=point_length,
            point_width=0.012,
        )
        for point_length in (0.012, 0.020)
    )
    return thick_web, thin_web


def build_finocyl_segments():
    thick_web, thin_web = (
        FinocylGrainSegmentFactory.build(
            length=0.1,
            outer_diameter=0.05,
            core_diameter=core_diameter,
            fin_length=0.005,
        )
        for core_diameter in (0.012, 0.024)
    )
    return thick_web, thin_web


@pytest.fixture(params=[build_star_segments, build_finocyl_segments])
def segments(request):
    return request.param()


@pytest.fixture
def web_distance(segments):
    thick_web, thin_web = segments
    return (thick_web.get_web_thickness() + thin_web.get_web_thickness()) / 2


@pytest.mark.parametrize("is_burnt_out_at_port", [True, False])
def test_center_of_gravity_is_that_of_the_burning_segment(
    segments, web_distance, is_burnt_out_at_port
):
    burning, burnt_out = segments
    ordered = [burning, burnt_out] if is_burnt_out_at_port else [burnt_out, burning]
    grain = grain_models.Grain(segments=ordered, spacing=SPACING)

    expected = burning.get_center_of_gravity(web_distance)
    if is_burnt_out_at_port:
        expected[0] += burnt_out.length + SPACING

    np.testing.assert_allclose(
        grain.get_center_of_gravity(web_distance), expected, rtol=1e-12, atol=1e-15
    )


@pytest.mark.parametrize("is_burnt_out_at_port", [True, False])
def test_moment_of_inertia_is_that_of_the_burning_segment(
    segments, web_distance, is_burnt_out_at_port
):
    burning, burnt_out = segments
    ordered = [burning, burnt_out] if is_burnt_out_at_port else [burnt_out, burning]
    grain = grain_models.Grain(segments=ordered, spacing=SPACING)

    expected = burning.get_moment_of_inertia(
        ideal_density=IDEAL_DENSITY, web_distance=web_distance
    )

    # round-off relative to the largest component
    np.testing.assert_allclose(
        grain.get_moment_of_inertia(
            ideal_density=IDEAL_DENSITY, web_distance=web_distance
        ),
        expected,
        atol=1e-12 * np.max(expected),
    )


def test_simulation_runs_past_the_first_burnout():
    thick_web, thin_web = build_star_segments()
    motor, params = motor_builders.build_rocketpy_example_motor(
        segments=[thick_web, thin_web]
    )

    result = machwave_simulation.InternalBallisticsSimulation(
        motor=motor, params=params
    ).run()

    has_propellant = result.propellant_mass > 0.0
    thin_web_mass = result.propellant_mass_per_segment[:, 1]
    assert np.any(has_propellant & (thin_web_mass == 0.0))
    assert np.all(np.isfinite(result.propellant_cog[has_propellant]))

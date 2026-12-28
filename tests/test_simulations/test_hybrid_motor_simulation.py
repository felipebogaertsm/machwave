"""End-to-end tests for the internal ballistics of hybrid motors."""

from __future__ import annotations

import dataclasses
import io

import numpy as np
import pytest

import machwave.core.mechanics as mechanics
import machwave.simulation as machwave_simulation
import machwave.simulation.hybrid as hybrid_simulation
from tests.test_simulations import motor_builders
from tests.test_simulations.conftest import (
    assert_recorded_arrays_aligned,
    run_simulation,
)

# not a multiple of the mass one step delivers, so the last step is a partial one
SHORT_BURN_OXIDIZER_MASS = 0.03

ROUND_OFF_TOLERANCE = 1e-12


@pytest.fixture(scope="module")
def grain_burnout():
    motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor()
    return motor, params, run_simulation(motor, params)


@pytest.fixture(scope="module")
def fluid_depletion():
    motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor(
        oxidizer_mass=SHORT_BURN_OXIDIZER_MASS
    )
    return motor, params, run_simulation(motor, params)


@pytest.fixture(scope="module")
def fluid_fuel():
    motor, params = motor_builders.build_fluid_fuel_hybrid_motor()
    return motor, params, run_simulation(motor, params)


@pytest.fixture(params=["grain_burnout", "fluid_depletion", "fluid_fuel"])
def any_run(request):
    return request.getfixturevalue(request.param)


def _get_expelled_mass(mass_flow_rate: np.ndarray, time_step: float) -> float:
    # each flow holds over the step it starts, and the last one starts no step
    return float(np.sum(mass_flow_rate[:-1]) * time_step)


def test_runs_from_ignition_to_burnout(any_run) -> None:
    motor, _, result = any_run

    assert isinstance(result, hybrid_simulation.HybridSimulationResult)
    assert result.end_burn
    assert result.end_thrust
    assert 0.0 < result.burn_time <= result.thrust_time
    assert result.propellant_mass[0] == pytest.approx(motor.initial_propellant_mass)
    assert result.total_impulse > 0.0
    assert_recorded_arrays_aligned(result)


def test_burn_ends_by_grain_burnout(grain_burnout) -> None:
    _, _, result = grain_burnout
    has_burnt_out = result.time >= result.burn_time

    assert result.solid_mass[-1] == 0.0
    assert result.final_fluid_mass_per_line["oxidizer"] > 0.0
    # the fluid stops with the grain
    assert (result.mass_flow_rate_per_line["oxidizer"][has_burnt_out] == 0.0).all()
    assert (result.mass_flow_rate_per_line["oxidizer"][~has_burnt_out] > 0.0).all()


def test_burn_ends_by_fluid_depletion(fluid_depletion) -> None:
    _, _, result = fluid_depletion
    has_burnt_out = result.time >= result.burn_time

    assert result.final_fluid_mass_per_line["oxidizer"] == 0.0
    assert result.solid_mass[-1] > 0.0
    # the grain stops with the fluid
    assert (result.solid_mass_flow_rate[has_burnt_out] == 0.0).all()
    assert (result.solid_mass_flow_rate[~has_burnt_out] > 0.0).all()


def test_fluid_consumed_is_the_integral_of_its_flow(any_run) -> None:
    motor, params, result = any_run
    line_name = motor.feed_system.line.name
    fluid_mass = result.fluid_mass_per_line[line_name]

    assert fluid_mass[0] - fluid_mass[-1] == pytest.approx(
        _get_expelled_mass(result.mass_flow_rate_per_line[line_name], params.d_t),
        rel=ROUND_OFF_TOLERANCE,
    )


def test_solid_consumed_is_the_integral_of_its_flow(any_run) -> None:
    _, params, result = any_run

    # the web takes explicit Euler steps and the grain tables end 0.1% off zero volume
    assert result.solid_mass[0] - result.solid_mass[-1] == pytest.approx(
        _get_expelled_mass(result.solid_mass_flow_rate, params.d_t), rel=2e-3
    )


def test_solid_mass_error_is_first_order_in_the_time_step() -> None:
    # depletes before the grain burns out, whose table residual does not converge
    motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor(oxidizer_mass=0.01)

    errors = []
    for time_step in (0.01, 0.005, 0.0025):
        result = run_simulation(motor, dataclasses.replace(params, d_t=time_step))
        consumed_mass = result.solid_mass[0] - result.solid_mass[-1]
        expelled_mass = _get_expelled_mass(result.solid_mass_flow_rate, time_step)
        errors.append(abs(consumed_mass - expelled_mass))

    observed_orders = np.log2(np.divide(errors[:-1], errors[1:]))
    # the higher order terms still show at these steps
    np.testing.assert_allclose(observed_orders, 1.0, atol=0.1)


def test_solid_flow_and_volume_growth_follow_the_regression_rate(
    grain_burnout,
) -> None:
    motor, _, result = grain_burnout
    port_area = np.array(
        [motor.grain.segments[0].get_port_area(web) for web in result.web]
    )
    # the step that burns out delivers the mass that was left
    is_full_step = result.time < result.time[result.solid_mass > 0.0][-1]

    np.testing.assert_allclose(
        result.fluid_mass_flux, result.mass_flow_rate_per_line["oxidizer"] / port_area
    )
    np.testing.assert_allclose(
        result.regression_rate,
        motor.propellant.regression_rate_coefficient
        * result.fluid_mass_flux**motor.propellant.regression_rate_exponent,
    )
    np.testing.assert_allclose(
        result.solid_mass_flow_rate[is_full_step],
        (
            motor.propellant.ideal_solid_density
            * result.burn_area
            * result.regression_rate
        )[is_full_step],
    )
    np.testing.assert_allclose(
        result.free_chamber_volume_rate, result.burn_area * result.regression_rate
    )


def test_mixture_ratio_is_oxidizer_over_fuel_with_a_fluid_oxidizer(
    fluid_depletion,
) -> None:
    _, _, result = fluid_depletion
    is_burning = result.time < result.burn_time

    np.testing.assert_allclose(
        result.oxidizer_to_fuel_ratio[is_burning],
        result.mass_flow_rate_per_line["oxidizer"][is_burning]
        / result.solid_mass_flow_rate[is_burning],
    )
    assert np.isnan(result.oxidizer_to_fuel_ratio[~is_burning]).all()


def test_mixture_ratio_is_oxidizer_over_fuel_with_a_fluid_fuel(fluid_fuel) -> None:
    _, _, result = fluid_fuel
    is_full_step = result.time < result.time[result.solid_mass > 0.0][-1]

    np.testing.assert_allclose(
        result.oxidizer_to_fuel_ratio[is_full_step],
        result.solid_mass_flow_rate[is_full_step]
        / result.mass_flow_rate_per_line["fuel"][is_full_step],
    )
    assert np.isnan(result.oxidizer_to_fuel_ratio[-1])


@pytest.mark.parametrize("last_step_fraction", [0.5, 0.01])
def test_a_partial_last_step_burns_at_the_full_flow(
    fluid_depletion, last_step_fraction
) -> None:
    _, params, nominal_result = fluid_depletion
    full_step_count = 100
    step_masses = nominal_result.mass_flow_rate_per_line["oxidizer"] * params.d_t
    motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor(
        oxidizer_mass=float(
            step_masses[:full_step_count].sum()
            + last_step_fraction * step_masses[full_step_count]
        )
    )

    result = run_simulation(motor, params)

    assert result.solid_mass_flow_rate[full_step_count] == pytest.approx(
        last_step_fraction * result.solid_mass_flow_rate[full_step_count - 1], rel=5e-3
    )
    # the mass flux drifts the most as the port opens, by 0.32% a step
    for series in (
        result.oxidizer_to_fuel_ratio,
        result.fluid_mass_flux,
        result.regression_rate,
    ):
        assert series[full_step_count] == pytest.approx(
            series[full_step_count - 1], rel=5e-3
        )
    assert not result.is_fluid_mass_flux_out_of_range.any()


def test_steady_chamber_pressure_balances_both_flows(grain_burnout) -> None:
    _, _, result = grain_burnout
    step = result.time.size // 2
    nozzle_mass_flow = (
        result.chamber_pressure[step]
        * result.effective_nozzle_throat_area[step]
        / result.characteristic_velocity[step]
    )
    inflow = (
        result.mass_flow_rate_per_line["oxidizer"][step]
        + result.solid_mass_flow_rate[step]
    )

    # the gas that fills the growing port is about 0.2% of the inflow
    assert nozzle_mass_flow == pytest.approx(inflow, rel=5e-3)


class TestFluidMassFluxRange:
    def test_a_flux_within_the_range_is_not_flagged(self, grain_burnout) -> None:
        _, _, result = grain_burnout

        assert not result.is_fluid_mass_flux_out_of_range.any()

    def test_flags_each_step_outside_the_range(self, fluid_depletion) -> None:
        _, _, nominal_result = fluid_depletion
        fluid_mass_flux = nominal_result.fluid_mass_flux
        max_fluid_mass_flux = float(np.median(fluid_mass_flux[fluid_mass_flux > 0.0]))
        motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor(
            oxidizer_mass=SHORT_BURN_OXIDIZER_MASS
        )
        motor.propellant.max_fluid_mass_flux = max_fluid_mass_flux
        result = run_simulation(motor, params)

        assert result.is_fluid_mass_flux_out_of_range.any()
        assert not result.is_fluid_mass_flux_out_of_range.all()
        np.testing.assert_array_equal(
            result.is_fluid_mass_flux_out_of_range,
            result.fluid_mass_flux > max_fluid_mass_flux,
        )


class TestMassProperties:
    def test_combine_the_tank_and_the_grain(self, grain_burnout) -> None:
        motor, _, result = grain_burnout
        line = motor.feed_system.line
        tank_state = line.tank.get_state(line.initial_state, volume=line.tank.volume)
        fluid_center_of_gravity, fluid_inertia = line.get_mass_properties(
            tank_state, placement=line.tank_placement
        )
        solid_density = motor.propellant.ideal_solid_density
        grain_center_of_gravity = motor.grain.get_center_of_gravity(0.0) + np.array(
            [motor.thrust_chamber.nozzle_exit_to_grain_port_distance, 0.0, 0.0]
        )

        center_of_gravity, inertia = mechanics.get_combined_mass_properties(
            masses=[line.tank.initial_fluid_mass, result.solid_mass[0]],
            centers_of_gravity=[fluid_center_of_gravity, grain_center_of_gravity],
            moments_of_inertia=[
                fluid_inertia,
                motor.grain.get_moment_of_inertia(solid_density),
            ],
        )

        np.testing.assert_allclose(result.propellant_cog[0], center_of_gravity)
        np.testing.assert_allclose(result.propellant_moi[0], inertia)

    def test_are_those_of_the_tank_after_grain_burnout(self, grain_burnout) -> None:
        motor, _, result = grain_burnout

        assert (
            result.propellant_cog[-1, 0]
            > motor.feed_system.line.tank_placement.nozzle_exit_to_aft_end_distance
        )

    def test_are_those_of_the_grain_after_fluid_depletion(
        self, fluid_depletion
    ) -> None:
        motor, _, result = fluid_depletion

        assert result.propellant_cog[-1, 0] == pytest.approx(
            motor.thrust_chamber.nozzle_exit_to_grain_port_distance
            + motor.grain.total_length / 2
        )

    def test_center_of_gravity_is_undefined_without_a_tank_placement(self) -> None:
        motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor(
            oxidizer_mass=SHORT_BURN_OXIDIZER_MASS, is_tank_placed=False
        )
        result = run_simulation(motor, params)

        # also once the tank is empty and only the grain is left
        assert np.isnan(result.propellant_cog).all()
        assert (result.propellant_moi == 0.0).all()


def test_splitting_the_grain_into_segments_keeps_the_burn(fluid_depletion) -> None:
    _, _, result = fluid_depletion
    motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor(
        oxidizer_mass=SHORT_BURN_OXIDIZER_MASS, segment_count=2
    )

    split_result = run_simulation(motor, params)

    # only the round-off of the summed segments, carried through the run
    np.testing.assert_allclose(split_result.thrust, result.thrust, rtol=1e-9)


def test_motor_is_re_runnable(fluid_depletion) -> None:
    motor, params, first_result = fluid_depletion

    np.testing.assert_array_equal(
        run_simulation(motor, params).thrust, first_result.thrust
    )


def test_a_fluid_that_cannot_feed_at_ignition_raises() -> None:
    motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor()
    # above the 7 MPa regulator setpoint
    params = dataclasses.replace(params, igniter_pressure=8e6)

    with pytest.raises(ValueError, match="'oxidizer' does not feed at ignition"):
        machwave_simulation.InternalBallisticsSimulation(motor, params).run()


def test_report_covers_the_fluid_and_the_grain(fluid_depletion) -> None:
    _, _, result = fluid_depletion
    file = io.StringIO()

    result.report(file=file)

    report = file.getvalue()
    assert "HYBRID MOTOR OPERATION RESULTS" in report
    assert "Oxidizer: 0.0000" in report
    assert f"Grain:    {result.solid_mass[-1]:.4f}" in report


def test_conditions_reach_the_nozzle_loss_model() -> None:
    motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor()
    state = hybrid_simulation.HybridMotorState(
        motor=motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )
    conditions = []
    evaluate = motor.nozzle_loss_model.evaluate
    motor.nozzle_loss_model.evaluate = lambda *args: (
        conditions.append(args[-1]) or evaluate(*args)
    )

    state.run_timestep(params.d_t, params.external_pressure)

    assert conditions[0].oxidizer_to_fuel_ratio == state.oxidizer_to_fuel_ratio[0]
    assert conditions[0].propellant_mass_flow_rate == pytest.approx(
        state.feed_system_state.mass_flow_rate_per_line["oxidizer"][0]
        + state.solid_mass_flow_rate[0]
    )

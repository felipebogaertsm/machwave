"""
End-to-end integration tests for BiliquidEngine internal ballistics
simulations.

The motor configuration lives in tests/test_simulations/motor_builders.py so
it can be reused by benchmarks under tests/benchmarks/.
"""

from __future__ import annotations

import copy
import dataclasses
import io
import math
import warnings

import numpy as np
import pytest
import scipy.constants

import machwave.core.geometric as geometric
import machwave.models.feed_systems as feed_systems_models
import machwave.models.motors as motors_models
import machwave.models.thrust_chamber as thrust_chamber_models
import machwave.simulation.biliquid as biliquid_simulation
import machwave.simulation.states as simulation_states
from tests.test_simulations import motor_builders
from tests.test_simulations.conftest import (
    assert_recorded_arrays_aligned,
    run_simulation,
)


@pytest.fixture(scope="module")
def simulated_motor_and_result() -> tuple[
    motors_models.BiliquidEngine, biliquid_simulation.BiliquidSimulationResult
]:
    motor, params = motor_builders.build_1kn_biliquid_engine()
    return motor, run_simulation(motor, params)


@pytest.fixture(scope="module")
def simulation_result(
    simulated_motor_and_result: tuple[
        motors_models.BiliquidEngine, biliquid_simulation.BiliquidSimulationResult
    ],
) -> biliquid_simulation.BiliquidSimulationResult:
    return simulated_motor_and_result[1]


def test_simulation_completes_with_terminal_state(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    assert isinstance(simulation_result, biliquid_simulation.BiliquidSimulationResult)
    assert simulation_result.end_thrust is True
    assert simulation_result.time.size > 1


def test_thrust_time_is_finite_and_positive(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    assert np.isfinite(simulation_result.thrust_time)
    assert simulation_result.thrust_time > 0.0


def test_time_step_longer_than_the_time_constant_matches_the_default_step(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    motor, params = motor_builders.build_1kn_biliquid_engine()

    coarse_time_step = 4e-4
    coarse_result = run_simulation(
        motor, dataclasses.replace(params, d_t=coarse_time_step)
    )

    # the steady state at 1 s does not depend on the step
    assert np.interp(
        1.0, coarse_result.time, coarse_result.chamber_pressure
    ) == pytest.approx(
        np.interp(1.0, simulation_result.time, simulation_result.chamber_pressure),
        rel=1e-9,
    )
    # burnout lands on a step and the impulse sum is trapezoidal. Measured 1.5e-5
    assert coarse_result.total_impulse == pytest.approx(
        simulation_result.total_impulse, rel=1e-4
    )


def test_motor_is_re_runnable() -> None:
    """A motor must produce identical results when simulated twice.

    Regression test for #321: the tank used to be drained in place during a
    run, so a second run started from an empty tank. With the tank stateless and
    the mass owned by the simulation state, re-running is reproducible.
    """
    motor, params = motor_builders.build_1kn_biliquid_engine()

    first = run_simulation(motor, params)
    second = run_simulation(motor, params)

    assert first.time.size == second.time.size
    np.testing.assert_array_equal(
        first.fluid_mass_per_line["oxidizer"], second.fluid_mass_per_line["oxidizer"]
    )
    np.testing.assert_array_equal(
        first.fluid_mass_per_line["fuel"], second.fluid_mass_per_line["fuel"]
    )
    np.testing.assert_array_equal(first.thrust, second.thrust)


def test_propellant_masses_are_monotone_non_increasing(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    series_by_name = {
        **{
            f"{name} mass": series
            for name, series in simulation_result.fluid_mass_per_line.items()
        },
        "propellant_mass": simulation_result.propellant_mass,
    }
    for series_name, series in series_by_name.items():
        diffs = np.diff(series)
        assert (diffs <= 1e-9).all(), (
            f"{series_name} increased between steps; max delta={diffs.max():.3e}"
        )
        assert series[-1] <= series[0]
        assert (series >= -1e-9).all(), (
            f"{series_name} went negative; min={series.min():.3e}"
        )


def test_chamber_pressure_and_thrust_are_physically_plausible(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    peak_pressure = float(np.max(simulation_result.chamber_pressure))
    peak_thrust = float(np.max(simulation_result.thrust))
    # A 1 kN-class biliquid engine should peak at 0.5 to 5 MPa chamber pressure
    # and produce on the order of 100 N to 10 kN of peak thrust.
    assert 0.5e6 < peak_pressure < 5.0e6, (
        f"peak chamber pressure {peak_pressure:.2e} Pa outside [5e5, 5e6]"
    )
    assert 100.0 < peak_thrust < 1.0e4, (
        f"peak thrust {peak_thrust:.2e} N outside [100, 1e4]"
    )
    # Flow separation bounds the overexpanded pressure-thrust term, so thrust
    # stays non-negative through tail-off.
    min_thrust = float(np.min(simulation_result.thrust))
    assert min_thrust >= 0.0, f"thrust dips negative: {min_thrust:.2e} N"


def test_recorded_per_timestep_arrays_are_aligned(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    assert_recorded_arrays_aligned(simulation_result)


def test_loss_fraction_series_match_model_components(
    simulated_motor_and_result: tuple[
        motors_models.BiliquidEngine, biliquid_simulation.BiliquidSimulationResult
    ],
) -> None:
    """The result exposes one named, in-range loss series per model component."""
    motor, result = simulated_motor_and_result
    component_names = set(motor.nozzle_loss_model.component_names)
    assert set(result.loss_fractions) == component_names
    assert result.loss_labels == motor.nozzle_loss_model.component_labels
    for series in result.loss_fractions.values():
        assert np.all(np.isfinite(series))
        assert np.all((series >= 0.0) & (series <= 1.0))


def test_report_includes_nozzle_losses(
    simulated_motor_and_result: tuple[
        motors_models.BiliquidEngine, biliquid_simulation.BiliquidSimulationResult
    ],
) -> None:
    """The printed report includes the nozzle efficiency and every loss label."""
    motor, result = simulated_motor_and_result
    buffer = io.StringIO()
    result.report(file=buffer)
    output = buffer.getvalue()

    assert "Average nozzle efficiency" in output
    for label in motor.nozzle_loss_model.component_labels.values():
        assert label in output


def test_thrust_coefficient_is_ideal_times_nozzle_efficiency(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    # The recorded thrust coefficient must be the corrected (derated) terms, so it
    # equals the ideal coefficient scaled by the realized nozzle efficiency.
    np.testing.assert_allclose(
        simulation_result.thrust_coefficient,
        simulation_result.ideal_thrust_coefficient
        * simulation_result.nozzle_efficiency,
        rtol=1e-9,
    )


def test_thrust_equals_thrust_coefficient_times_chamber_pressure_times_throat_area(
    simulated_motor_and_result: tuple[
        motors_models.BiliquidEngine, biliquid_simulation.BiliquidSimulationResult
    ],
) -> None:
    motor, result = simulated_motor_and_result
    throat_area = motor.thrust_chamber.nozzle.get_throat_area()
    np.testing.assert_allclose(
        result.thrust,
        result.thrust_coefficient * result.chamber_pressure * throat_area,
        rtol=1e-9,
    )


def test_exit_pressure_is_finite_and_positive(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    assert np.all(np.isfinite(simulation_result.exit_pressure))
    assert np.all(simulation_result.exit_pressure > 0.0)


def test_the_oxidizer_element_flows_less_than_its_incompressible_limit() -> None:
    first_oxidizer_flows = {}
    for non_equilibrium_factor in (1.0, math.inf):
        motor, params = motor_builders.build_1kn_biliquid_engine(dyer_oxidizer=True)
        elements = motor.thrust_chamber.injector.elements
        motor.thrust_chamber.injector = thrust_chamber_models.Injector(
            elements={
                **elements,
                "oxidizer": dataclasses.replace(
                    elements["oxidizer"],
                    non_equilibrium_factor=non_equilibrium_factor,
                ),
            }
        )
        state = biliquid_simulation.BiliquidEngineState(
            motor=motor,
            igniter_pressure=params.igniter_pressure,
            external_pressure=params.external_pressure,
        )
        state.run_timestep(d_t=params.d_t, external_pressure=params.external_pressure)
        first_oxidizer_flows[non_equilibrium_factor] = state.mass_flow_rate_per_line[
            "oxidizer"
        ][-1]

    assert 0.0 < first_oxidizer_flows[1.0] < first_oxidizer_flows[math.inf]


def test_propellant_mass_properties_are_recorded_every_timestep(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    assert simulation_result.propellant_cog.shape == (simulation_result.time.size, 3)
    assert simulation_result.propellant_moi.shape == (
        simulation_result.time.size,
        3,
        3,
    )
    assert np.all(np.isfinite(simulation_result.propellant_moi))


def test_propellant_center_of_gravity_stays_within_the_tanks(
    simulated_motor_and_result: tuple[
        motors_models.BiliquidEngine, biliquid_simulation.BiliquidSimulationResult
    ],
) -> None:
    motor, result = simulated_motor_and_result
    tank_ends = [
        (
            placement.nozzle_exit_to_aft_end_distance,
            placement.nozzle_exit_to_aft_end_distance
            + line.tank.volume / geometric.get_circle_area(placement.inner_diameter),
        )
        for line in motor.feed_system.lines.values()
        if (placement := line.tank_placement) is not None
    ]

    assert np.all(result.propellant_cog[:, 0] > min(aft for aft, _ in tank_ends))
    assert np.all(
        result.propellant_cog[:, 0] < max(forward for _, forward in tank_ends)
    )


def test_initial_propellant_mass_properties_are_the_loaded_tanks(
    simulated_motor_and_result: tuple[
        motors_models.BiliquidEngine, biliquid_simulation.BiliquidSimulationResult
    ],
) -> None:
    motor, result = simulated_motor_and_result
    feed_system = motor.feed_system

    loaded_center_of_gravity, loaded_moment_of_inertia = (
        feed_system.get_propellant_mass_properties(
            {name: line.initial_state for name, line in feed_system.lines.items()}
        )
    )

    np.testing.assert_allclose(result.propellant_cog[0], loaded_center_of_gravity)
    np.testing.assert_allclose(result.propellant_moi[0], loaded_moment_of_inertia)


def test_unplaced_tanks_leave_no_center_of_gravity_and_zero_inertia() -> None:
    motor, params = motor_builders.build_1kn_biliquid_engine()
    feed_system = motor.feed_system
    motor.feed_system = feed_systems_models.StackedTankPressureFedFeedSystem(
        lines=[
            dataclasses.replace(line, tank_placement=None)
            for line in feed_system.lines.values()
        ],
        pressurizing_line=feed_system.pressurizing_line,
        piston_loss=feed_system.piston_loss,
    )
    state = biliquid_simulation.BiliquidEngineState(
        motor=motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )

    state.run_timestep(d_t=params.d_t, external_pressure=params.external_pressure)

    assert np.isnan(state.propellant_cog[-1]).all()
    np.testing.assert_array_equal(state.propellant_moi[-1], np.zeros((3, 3)))


def _build_state_for_burnout_test() -> biliquid_simulation.BiliquidEngineState:
    motor, params = motor_builders.build_1kn_biliquid_engine()
    return biliquid_simulation.BiliquidEngineState(
        motor=motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )


def test_run_timestep_sets_end_burn_when_fuel_exhausts() -> None:
    state = _build_state_for_burnout_test()
    state.fluid_mass_per_line["fuel"][-1] = 1e-9

    state.run_timestep(d_t=1e-4, external_pressure=1e5)

    assert state.end_burn is True
    assert state.burn_time == pytest.approx(state.time[-1])


def test_run_timestep_sets_end_burn_when_oxidizer_exhausts() -> None:
    state = _build_state_for_burnout_test()
    state.fluid_mass_per_line["oxidizer"][-1] = 1e-9

    state.run_timestep(d_t=1e-4, external_pressure=1e5)

    assert state.end_burn is True
    assert state.burn_time == pytest.approx(state.time[-1])


def test_run_timestep_sets_end_burn_when_a_fixed_line_drop_reaches_the_chamber() -> (
    None
):
    motor, params = motor_builders.build_1kn_biliquid_engine()
    lines = motor.feed_system.lines
    oxidizer_tank = lines["oxidizer"].tank
    head_pressure = oxidizer_tank.get_pressure(oxidizer_tank.initial_fluid_mass)
    fixed_drop_motor = copy.copy(motor)
    fixed_drop_motor.feed_system = feed_systems_models.StackedTankPressureFedFeedSystem(
        lines=[
            lines["oxidizer"],
            dataclasses.replace(
                lines["fuel"],
                resistance=feed_systems_models.FixedPressureDrop(
                    pressure_drop=head_pressure
                ),
            ),
        ],
        pressurizing_line="oxidizer",
        piston_loss=1e5,
    )
    state = biliquid_simulation.BiliquidEngineState(
        motor=fixed_drop_motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )

    state.run_timestep(d_t=1e-4, external_pressure=1e5)

    assert state.mass_flow_rate_per_line["fuel"][-1] == 0.0
    assert state.end_burn is True
    assert state.burn_time == pytest.approx(state.time[-1])


def test_a_quadratic_line_loss_feeds_within_its_design_drop_of_the_head() -> None:
    """A fixed 2 bar line loss would have ended the burn this close to the head."""
    state = _build_state_for_burnout_test()
    feed_system = state.motor.feed_system
    head_states = feed_system.get_head_states(
        {name: line.initial_state for name, line in feed_system.lines.items()}
    )
    state.chamber_pressure[-1] = (
        min(head.pressure for head in head_states.values()) - 1e4
    )

    state.run_timestep(d_t=1e-4, external_pressure=1e5)

    assert state.end_burn is False
    assert all(series[-1] > 0.0 for series in state.mass_flow_rate_per_line.values())


def test_a_line_capped_at_its_remaining_mass_drains_to_zero() -> None:
    state = _build_state_for_burnout_test()
    mass_that_rounds_up_through_the_time_step = 1.0000000000000006e-10
    state.fluid_mass_per_line["fuel"][-1] = mass_that_rounds_up_through_the_time_step

    state.run_timestep(d_t=1e-4, external_pressure=1e5)

    assert state.fluid_mass_per_line["fuel"][-1] == 0.0


def test_flows_stop_after_fuel_exhausts() -> None:
    """The oxidizer is not burned on its own once the fuel is gone."""
    state = _build_state_for_burnout_test()
    state.fluid_mass_per_line["fuel"][-1] = 1e-9

    state.run_timestep(d_t=1e-4, external_pressure=1e5)
    assert state.end_burn is True
    oxidizer_mass_at_burnout = state.fluid_mass_per_line["oxidizer"][-1]
    assert oxidizer_mass_at_burnout > 0.0

    state.run_timestep(d_t=1e-4, external_pressure=1e5)

    assert state.mass_flow_rate_per_line["fuel"][-1] == 0.0
    assert state.mass_flow_rate_per_line["oxidizer"][-1] == 0.0
    assert np.isnan(state.oxidizer_to_fuel_ratio[-1])
    assert state.fluid_mass_per_line["oxidizer"][-1] == oxidizer_mass_at_burnout


def test_flows_stop_after_oxidizer_exhausts() -> None:
    """The fuel is not burned on its own once the oxidizer is gone."""
    state = _build_state_for_burnout_test()
    state.fluid_mass_per_line["oxidizer"][-1] = 1e-9

    state.run_timestep(d_t=1e-4, external_pressure=1e5)
    assert state.end_burn is True
    fuel_mass_at_burnout = state.fluid_mass_per_line["fuel"][-1]
    assert fuel_mass_at_burnout > 0.0

    state.run_timestep(d_t=1e-4, external_pressure=1e5)

    assert state.mass_flow_rate_per_line["fuel"][-1] == 0.0
    assert state.mass_flow_rate_per_line["oxidizer"][-1] == 0.0
    assert np.isnan(state.oxidizer_to_fuel_ratio[-1])
    assert state.fluid_mass_per_line["fuel"][-1] == fuel_mass_at_burnout


def test_surviving_propellant_stops_draining_after_burnout(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    """Tail-off is a blowdown: neither tank feeds the chamber past burnout."""
    assert simulation_result.burn_time is not None
    after_burnout = simulation_result.time >= simulation_result.burn_time
    assert after_burnout.sum() > 1, "run ended at burnout, tail-off not exercised"

    for series_name, full_series in simulation_result.fluid_mass_per_line.items():
        series = full_series[after_burnout]
        assert (series == series[0]).all(), f"{series_name} kept draining after burnout"


def test_specific_impulse_divides_by_the_expelled_propellant_mass(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    """Propellant stranded in a tank at the end of the run is not counted."""
    stranded_mass = sum(simulation_result.final_fluid_mass_per_line.values())
    assert stranded_mass > 0.0, "run left no propellant behind"

    expelled_mass = simulation_result.initial_propellant_mass - stranded_mass
    assert simulation_result.specific_impulse == pytest.approx(
        simulation_result.total_impulse / expelled_mass / scipy.constants.g
    )


def test_tail_off_terminates_thrust_against_zero_ambient_pressure() -> None:
    """Against zero ambient pressure the nozzle stays choked, so tail-off ends it."""
    state = _build_state_for_burnout_test()
    state.fluid_mass_per_line["fuel"][-1] = 1e-9

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        while not state.end_thrust:
            state.run_timestep(d_t=1e-4, external_pressure=0.0)

    assert state.end_burn is True
    assert state.thrust[-1] < (
        simulation_states.TAIL_OFF_THRUST_FRACTION * state.peak_thrust
    )


def test_unchoked_run_with_propellant_remaining_leaves_burn_time_undefined() -> None:
    """Thrust termination on its own never defines a burn time."""
    state = _build_state_for_burnout_test()

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        state.run_timestep(d_t=1e-4, external_pressure=1e5)
        # Un-chokes the nozzle while both tanks still hold propellant.
        state.run_timestep(d_t=1e-4, external_pressure=state.chamber_pressure[-1])

    assert state.end_thrust is True
    assert state.end_burn is False
    assert state.propellant_mass[-1] > 0.0
    assert state.burn_time is None

    result = state.build_result()
    assert result.burn_time is None

    buffer = io.StringIO()
    result.report(file=buffer)
    assert "Burnout time: not reached" in buffer.getvalue()


def test_live_mixture_ratio_drives_cea() -> None:
    motor, params = motor_builders.build_1kn_biliquid_engine()
    state = biliquid_simulation.BiliquidEngineState(
        motor=motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )

    design_ratio = motor.propellant.oxidizer_to_fuel_ratio
    assert design_ratio is not None

    deviation_sample: tuple[float, float] | None = None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        while not state.end_thrust:
            state.run_timestep(params.d_t, params.external_pressure)
            if state.mass_flow_rate_per_line["fuel"][-1] <= 0.0:
                continue
            live_ratio = state.oxidizer_to_fuel_ratio[-1]
            if abs(live_ratio - design_ratio) > 1e-6:
                deviation_sample = (live_ratio, state.chamber_pressure[-1])

    assert deviation_sample is not None, (
        "Live oxidizer/fuel mass flow ratio never deviated from the design ratio"
    )
    live_ratio, live_chamber_pressure = deviation_sample

    live_props = motor.propellant.evaluate(
        chamber_pressure=live_chamber_pressure,
        expansion_ratio=motor.thrust_chamber.nozzle.expansion_ratio,
        mixture_ratio=live_ratio,
    )
    design_props = motor.propellant.evaluate(
        chamber_pressure=live_chamber_pressure,
        expansion_ratio=motor.thrust_chamber.nozzle.expansion_ratio,
        mixture_ratio=design_ratio,
    )
    assert (
        live_props.adiabatic_flame_temperature
        != design_props.adiabatic_flame_temperature
    )


def test_simulation_runs_through_burnout_without_crashing(
    simulation_result: biliquid_simulation.BiliquidSimulationResult,
) -> None:
    assert simulation_result.end_thrust is True
    assert simulation_result.propellant_mass[-1] <= simulation_result.propellant_mass[0]


def test_efficiency_derates_the_chamber_not_the_thrust_coefficient() -> None:
    """The efficiency acts on the chamber side, not the thrust coefficient.

    The nozzle efficiency applied to the thrust coefficient depends only on
    geometry and nozzle losses, so it does not depend on the characteristic
    velocity efficiency. That efficiency derates the characteristic velocity of
    the chamber, so the chamber-pressure path responds to it.
    """

    def first_step(
        characteristic_velocity_efficiency: float,
    ) -> biliquid_simulation.BiliquidEngineState:
        motor, params = motor_builders.build_1kn_biliquid_engine()
        motor.characteristic_velocity_efficiency = characteristic_velocity_efficiency
        state = biliquid_simulation.BiliquidEngineState(
            motor=motor,
            igniter_pressure=params.igniter_pressure,
            external_pressure=params.external_pressure,
        )
        state.run_timestep(d_t=params.d_t, external_pressure=params.external_pressure)
        return state

    full = first_step(1.0)
    derated = first_step(0.5)

    assert derated.nozzle_efficiency[-1] == pytest.approx(full.nozzle_efficiency[-1])
    assert derated.chamber_pressure[-1] != pytest.approx(full.chamber_pressure[-1])


@pytest.mark.parametrize(
    "characteristic_velocity_efficiency, discharge_coefficient",
    [(1.0, 1.0), (0.9, 1.0), (0.9, 0.9)],
)
def test_the_steady_state_delivers_the_recorded_characteristic_velocity(
    characteristic_velocity_efficiency: float, discharge_coefficient: float
) -> None:
    """At steady state, pressure times throat area over mass flow is the real c*."""
    motor, params = motor_builders.build_1kn_biliquid_engine()
    motor.characteristic_velocity_efficiency = characteristic_velocity_efficiency
    motor.thrust_chamber.nozzle.discharge_coefficient = discharge_coefficient
    state = biliquid_simulation.BiliquidEngineState(
        motor=motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )
    while not state.end_thrust:
        state.run_timestep(d_t=params.d_t, external_pressure=params.external_pressure)
    result = state.result_class.from_state(state)
    steady_state_index = 199

    # the step computed its flows at the pressure it started from
    chamber_pressure = result.chamber_pressure[steady_state_index]
    # steady to round-off, so the stored gas term is negligible
    assert result.chamber_pressure[steady_state_index + 1] == pytest.approx(
        chamber_pressure, rel=1e-12
    )
    mass_flow = sum(
        series[steady_state_index] for series in result.mass_flow_rate_per_line.values()
    )
    throat_area = motor.thrust_chamber.nozzle.get_throat_area()
    delivered_characteristic_velocity = (
        chamber_pressure * discharge_coefficient * throat_area / mass_flow
    )

    # the pressure change allowed above leaves an inflow-outflow imbalance of at most
    # 1e-12 times the residence time over the step, far inside this tolerance
    assert delivered_characteristic_velocity == pytest.approx(
        result.characteristic_velocity[steady_state_index], rel=1e-9
    )
    # one multiplication, so only round-off separates them
    assert result.characteristic_velocity[steady_state_index] == pytest.approx(
        characteristic_velocity_efficiency
        * result.ideal_characteristic_velocity[steady_state_index],
        rel=1e-12,
    )

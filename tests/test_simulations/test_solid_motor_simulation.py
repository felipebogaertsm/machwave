"""
End-to-end integration tests for SolidMotor internal ballistics simulations.

The motor configurations live in tests/test_simulations/motor_builders.py so
they can be reused by benchmarks under tests/benchmarks/.
"""

from __future__ import annotations

import dataclasses
import io
import warnings
from typing import Callable

import numpy as np
import pytest

import machwave.core.compressible_flow.isentropic as isentropic
import machwave.models.motors as motors_models
import machwave.models.nozzle_losses as nozzle_losses
import machwave.models.nozzle_losses.components.constant as constant
import machwave.models.nozzle_losses.components.spp1975 as spp1975
import machwave.models.propellants as propellants
import machwave.simulation as machwave_simulation
import machwave.simulation.solid as solid_simulation
import machwave.simulation.states as simulation_states
from tests.test_simulations import motor_builders
from tests.test_simulations.conftest import (
    assert_recorded_arrays_aligned,
    run_simulation,
)

SolidMotorBuilder = Callable[
    [],
    tuple[
        motors_models.SolidMotor, machwave_simulation.InternalBallisticsSimulationParams
    ],
]


SOLID_MOTOR_BUILDERS: tuple[SolidMotorBuilder, ...] = (
    motor_builders.build_apcp_motor,
    motor_builders.build_kappa_rnakka_motor,
    motor_builders.build_nero_motor,
)


@pytest.fixture(
    scope="module",
    params=SOLID_MOTOR_BUILDERS,
    ids=lambda builder: builder.__name__.removeprefix("build_"),
)
def simulation_result(
    request: pytest.FixtureRequest,
) -> solid_simulation.SolidSimulationResult:
    motor, params = request.param()
    return run_simulation(motor, params)


def test_simulation_completes_with_terminal_state(
    simulation_result: solid_simulation.SolidSimulationResult,
) -> None:
    assert isinstance(simulation_result, solid_simulation.SolidSimulationResult)
    assert simulation_result.end_thrust is True
    assert simulation_result.end_burn is True
    assert simulation_result.time.size > 1


def test_burn_time_and_thrust_time_are_finite_and_ordered(
    simulation_result: solid_simulation.SolidSimulationResult,
) -> None:
    # These motors burn out before the nozzle un-chokes, so burnout is defined.
    assert simulation_result.burn_time is not None
    assert np.isfinite(simulation_result.burn_time)
    assert np.isfinite(simulation_result.thrust_time)
    assert simulation_result.burn_time > 0.0
    assert simulation_result.thrust_time > 0.0
    # Thrust persists at least until the burn ends, then decays once the
    # nozzle becomes unchoked.
    assert simulation_result.thrust_time >= simulation_result.burn_time


def test_propellant_mass_is_monotone_non_increasing(
    simulation_result: solid_simulation.SolidSimulationResult,
) -> None:
    propellant_mass = simulation_result.propellant_mass
    diffs = np.diff(propellant_mass)
    # Allow tiny floating-point noise but no real growth between steps.
    assert (diffs <= 1e-9).all(), (
        f"propellant mass increased between steps; max delta={diffs.max():.3e}"
    )
    assert propellant_mass[-1] <= propellant_mass[0]


def test_chamber_pressure_and_thrust_are_physically_plausible(
    simulation_result: solid_simulation.SolidSimulationResult,
) -> None:
    peak_pressure = float(np.max(simulation_result.chamber_pressure))
    peak_thrust = float(np.max(simulation_result.thrust))
    # Hobbyist-to-experimental solid motors should peak between roughly 1 MPa
    # and 30 MPa chamber pressure, producing thrust in the 100 N to 100 kN range.
    assert 1.0e6 < peak_pressure < 30.0e6, (
        f"peak chamber pressure {peak_pressure:.2e} Pa outside [1e6, 3e7]"
    )
    assert 100.0 < peak_thrust < 1.0e5, (
        f"peak thrust {peak_thrust:.2e} N outside [100, 1e5]"
    )
    # Flow separation bounds the overexpanded pressure-thrust term, so thrust
    # stays non-negative through tail-off.
    min_thrust = float(np.min(simulation_result.thrust))
    assert min_thrust >= 0.0, f"thrust dips negative: {min_thrust:.2e} N"
    assert simulation_result.total_impulse > 0
    assert simulation_result.specific_impulse > 0


def test_recorded_per_timestep_arrays_are_aligned(
    simulation_result: solid_simulation.SolidSimulationResult,
) -> None:
    assert_recorded_arrays_aligned(simulation_result)


def test_exit_pressure_is_finite_and_positive(
    simulation_result: solid_simulation.SolidSimulationResult,
) -> None:
    assert np.all(np.isfinite(simulation_result.exit_pressure))
    assert np.all(simulation_result.exit_pressure > 0.0)


def test_thrust_equals_thrust_coefficient_times_chamber_pressure_times_throat_area():
    motor, params = motor_builders.build_nero_motor()
    discharge_coefficient = 0.9
    motor.thrust_chamber.nozzle = dataclasses.replace(
        motor.thrust_chamber.nozzle, discharge_coefficient=discharge_coefficient
    )
    result = run_simulation(motor, params)
    geometric_throat_area = motor.thrust_chamber.nozzle.get_throat_area()
    effective_throat_area = discharge_coefficient * geometric_throat_area
    np.testing.assert_allclose(
        result.geometric_nozzle_throat_area, geometric_throat_area, rtol=1e-12
    )
    np.testing.assert_allclose(
        result.effective_nozzle_throat_area, effective_throat_area, rtol=1e-12
    )
    np.testing.assert_allclose(
        result.thrust,
        result.thrust_coefficient * result.chamber_pressure * effective_throat_area,
        rtol=1e-9,
    )


def test_loss_fraction_series_match_model_components() -> None:
    """The result exposes one named, in-range loss series per model component."""
    motor, params = motor_builders.build_nero_motor()
    result = run_simulation(motor, params)

    component_names = set(motor.nozzle_loss_model.component_names)
    assert set(result.loss_fractions) == component_names
    assert result.loss_labels == motor.nozzle_loss_model.component_labels
    for series in result.loss_fractions.values():
        assert np.all(np.isfinite(series))
        assert np.all((series >= 0.0) & (series <= 1.0))


def test_chamber_pressure_uses_the_motor_characteristic_velocity_efficiency() -> None:
    """A more efficient motor reaches a higher pressure after one identical step."""

    def first_step_chamber_pressure(characteristic_velocity_efficiency: float) -> float:
        motor, params = motor_builders.build_nero_motor()
        motor.characteristic_velocity_efficiency = characteristic_velocity_efficiency
        state = solid_simulation.SolidMotorState(
            motor=motor,
            igniter_pressure=params.igniter_pressure,
            external_pressure=params.external_pressure,
        )
        state.run_timestep(d_t=params.d_t, external_pressure=params.external_pressure)
        return state.chamber_pressure[-1]

    assert first_step_chamber_pressure(1.0) > first_step_chamber_pressure(0.5)


@pytest.mark.parametrize("characteristic_velocity_efficiency", [1.0, 0.9])
def test_mid_burn_delivers_the_recorded_characteristic_velocity(
    characteristic_velocity_efficiency: float,
) -> None:
    """Mid-burn, pressure times throat area over nozzle mass flow is the real c*."""
    motor, params = motor_builders.build_nero_motor()
    motor.characteristic_velocity_efficiency = characteristic_velocity_efficiency
    state = solid_simulation.SolidMotorState(
        motor=motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )
    while not state.end_thrust:
        state.run_timestep(d_t=params.d_t, external_pressure=params.external_pressure)
    result = state.result_class.from_state(state)
    mid_burn_index = 50

    chamber_pressure = result.chamber_pressure[mid_burn_index]
    properties = motor.propellant.evaluate(
        chamber_pressure=chamber_pressure,
        expansion_ratio=motor.thrust_chamber.nozzle.expansion_ratio,
    )
    # the stored gas is at the adiabatic flame temperature
    stored_gas_mass = [
        result.chamber_pressure[i]
        * result.free_chamber_volume[i]
        / properties.chamber_combustion_products.pressure_to_density_ratio
        for i in (mid_burn_index - 1, mid_burn_index + 1)
    ]
    stored_gas_mass_rate = (stored_gas_mass[1] - stored_gas_mass[0]) / (2 * params.d_t)
    nozzle_mass_flow = (
        float(np.sum(state.grain_segment_mass_flow[mid_burn_index]))
        - stored_gas_mass_rate
    )
    nozzle = motor.thrust_chamber.nozzle
    delivered_characteristic_velocity = (
        chamber_pressure
        * nozzle.discharge_coefficient
        * nozzle.get_throat_area()
        / nozzle_mass_flow
    )

    # the rebuilt nozzle flow pairs a central difference of the stored gas with the
    # inflow recorded at the start of the step, which makes it first order in time: at
    # this step it misses by a measured 2.6e-5 at an efficiency of 1 and 5.2e-5 at 0.9
    # (and by up to 1.6e-3 at steps 25 and 75), while the core tests check the relation
    # exactly
    assert delivered_characteristic_velocity == pytest.approx(
        result.characteristic_velocity[mid_burn_index], rel=1e-4
    )
    # one multiplication, so only round-off separates them
    assert result.characteristic_velocity[mid_burn_index] == pytest.approx(
        characteristic_velocity_efficiency
        * result.ideal_characteristic_velocity[mid_burn_index],
        rel=1e-12,
    )


def test_report_includes_nozzle_losses() -> None:
    """The printed report includes the nozzle efficiency and every loss label."""
    motor, params = motor_builders.build_nero_motor()
    result = run_simulation(motor, params)

    buffer = io.StringIO()
    result.report(file=buffer)
    output = buffer.getvalue()

    assert "Average geometric throat area" in output
    assert "Average effective throat area" in output
    assert "Average nozzle efficiency" in output
    for label in motor.nozzle_loss_model.component_labels.values():
        assert label in output


def test_result_records_the_real_and_the_ideal_characteristic_velocity() -> None:
    """The real c* is the efficiency times the ideal c* on every step."""
    motor, params = motor_builders.build_nero_motor()
    motor.characteristic_velocity_efficiency = 0.9
    result = run_simulation(motor, params)

    assert np.all(result.ideal_characteristic_velocity > 0.0)
    # one multiplication, so only round-off separates them
    np.testing.assert_allclose(
        result.characteristic_velocity,
        0.9 * result.ideal_characteristic_velocity,
        rtol=1e-12,
    )


def test_all_both_targets_match_legacy_scalar_correction() -> None:
    """With every loss on both thrust coefficient terms, the per-term model
    reduces to the legacy ideal C_F times the nozzle efficiency.

    This guards the boundary-layer and two-phase numerics (which read the
    geometric expansion ratio) and the composition math against the previous
    single-scalar correction.
    """
    motor, params = motor_builders.build_nero_motor()
    motor.nozzle_loss_model = nozzle_losses.NozzleLossModel(
        [
            spp1975.KineticsLoss(),
            spp1975.BoundaryLayerLoss(),
            spp1975.TwoPhaseFlowLoss(),
            constant.ConstantFractionLoss(0.12, name="other_losses"),
        ],
        mixture_type=propellants.MixtureType.SOLID,
    )
    result = run_simulation(motor, params)

    np.testing.assert_allclose(
        result.thrust_coefficient,
        result.ideal_thrust_coefficient * result.nozzle_efficiency,
        rtol=1e-12,
    )


def test_vacuum_run_terminates_on_tail_off() -> None:
    """Against zero ambient pressure the nozzle stays choked, so tail-off ends it."""
    motor, params = motor_builders.build_nero_motor()
    result = run_simulation(motor, dataclasses.replace(params, external_pressure=0.0))

    assert result.end_thrust is True
    assert result.end_burn is True
    assert result.burn_time is not None
    assert result.thrust_time > result.burn_time
    peak_thrust = float(np.max(result.thrust))
    assert result.thrust[-1] < simulation_states.TAIL_OFF_THRUST_FRACTION * peak_thrust


def test_sea_level_run_still_ends_on_loss_of_choking() -> None:
    """Tail-off sits far below the un-choking pressure, so it never preempts it."""
    motor, params = motor_builders.build_nero_motor()
    result = run_simulation(motor, params)

    propellant_properties = motor.propellant.properties
    assert propellant_properties is not None
    assert not isentropic.is_flow_choked(
        float(result.chamber_pressure[-1]),
        params.external_pressure,
        isentropic.get_critical_pressure_ratio(propellant_properties.k_chamber),
    )
    peak_thrust = float(np.max(result.thrust))
    assert result.thrust[-1] > simulation_states.TAIL_OFF_THRUST_FRACTION * peak_thrust


def _run_until_unchoked_with_propellant_remaining() -> solid_simulation.SolidMotorState:
    """Step a solid motor until the nozzle un-chokes with grain left to burn.

    Raising the ambient pressure to the chamber pressure un-chokes the nozzle
    and terminates thrust long before the propellant is consumed.
    """
    motor, params = motor_builders.build_nero_motor()
    state = solid_simulation.SolidMotorState(
        motor=motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        for _ in range(3):
            state.run_timestep(
                d_t=params.d_t, external_pressure=params.external_pressure
            )
        state.run_timestep(d_t=params.d_t, external_pressure=state.chamber_pressure[-1])
    return state


def test_unchoked_run_with_propellant_remaining_leaves_burn_time_undefined() -> None:
    """Thrust termination on its own never defines a burn time."""
    state = _run_until_unchoked_with_propellant_remaining()

    assert state.end_thrust is True
    assert state.end_burn is False
    assert state.propellant_mass[-1] > 0.0
    assert state.burn_time is None
    assert state.thrust_time > 0.0


def test_undefined_burn_time_still_builds_a_result_and_a_report() -> None:
    """A run that never burns out reports the thrust time and no burnout time."""
    result = _run_until_unchoked_with_propellant_remaining().build_result()

    assert result.burn_time is None

    buffer = io.StringIO()
    result.report(file=buffer)
    output = buffer.getvalue()

    assert "Burnout time: not reached" in output
    assert f"thrust time: {result.thrust_time:.3f} s" in output


def test_moment_of_inertia_is_guarded_past_burnout() -> None:
    """Past burnout the loop records a zero inertia tensor instead of crashing.

    A 3D grain raises past its web thickness, and the simulation keeps advancing
    the web after burnout until the flow un-chokes. The loop must skip the mass
    property queries once the propellant is gone, mirroring the center-of-gravity
    guard, rather than querying the grain out of range.
    """
    motor, params = motor_builders.build_finocyl_motor()
    state = solid_simulation.SolidMotorState(
        motor=motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )
    # Fully consumed: volume and mass are zero, and a direct moment-of-inertia
    # query at this web would raise GrainGeometryError.
    state.web = [motor.grain.segments[0].get_web_thickness() * 1.5]

    state.run_timestep(d_t=params.d_t, external_pressure=params.external_pressure)

    np.testing.assert_array_equal(state.propellant_moi[-1], np.zeros((3, 3)))
    assert np.all(np.isnan(state.propellant_cog[-1]))


def test_time_step_longer_than_the_time_constant_keeps_the_pressure_positive() -> None:
    motor, params = motor_builders.build_finocyl_motor()

    result = run_simulation(motor, params)

    assert np.all(result.chamber_pressure > 0.0)
    assert len(result.chamber_pressure_substep_count) == len(result.time) - 1
    assert result.chamber_pressure_substep_count.max() > 1


def test_propellant_center_of_gravity_is_measured_from_the_nozzle_exit() -> None:
    """The recorded center of gravity sits in the motor frame, not the grain frame."""
    motor, params = motor_builders.build_apcp_motor()
    state = solid_simulation.SolidMotorState(
        motor=motor,
        igniter_pressure=params.igniter_pressure,
        external_pressure=params.external_pressure,
    )

    state.run_timestep(d_t=params.d_t, external_pressure=params.external_pressure)

    assert state.propellant_cog[-1][0] == pytest.approx(
        motor.grain.get_center_of_gravity(web_distance=0.0)[0]
        + motor.thrust_chamber.nozzle_exit_to_grain_port_distance
    )


def test_propellant_moment_of_inertia_is_unchanged_by_the_nozzle_exit_offset() -> None:
    """The offset must land after the parallel axis step, leaving inertia alone."""
    tensors = []
    for offset in (0.0, 0.25):
        motor, params = motor_builders.build_apcp_motor()
        motor.thrust_chamber.nozzle_exit_to_grain_port_distance = offset
        state = solid_simulation.SolidMotorState(
            motor=motor,
            igniter_pressure=params.igniter_pressure,
            external_pressure=params.external_pressure,
        )
        state.run_timestep(d_t=params.d_t, external_pressure=params.external_pressure)
        tensors.append(state.propellant_moi[-1])

    np.testing.assert_allclose(tensors[0], tensors[1])

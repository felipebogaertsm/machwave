"""Tests for the RocketPy Motor adapter."""

import dataclasses
import types

import numpy as np
import pytest
import rocketpy

import machwave.adapters.rocketpy as rocketpy_adapters
import machwave.core.conversions as conversions
import machwave.models.motors as motors_models
import machwave.simulation.biliquid.results as biliquid_results
import machwave.simulation.solid.results as solid_results
from tests.factories import (
    BatesSegmentFactory,
    BiliquidEngineFactory,
    SolidMotorFactory,
    SolidMotorThrustChamberFactory,
    StackedTankPressureFedFeedSystemFactory,
    StarGrainSegmentFactory,
    TankPlacementFactory,
)
from tests.test_simulations import motor_builders
from tests.test_simulations.conftest import run_simulation

RAIL_LENGTH = 5.2
# past the burnout of every example motor
FLIGHT_TIME_PAST_BURNOUT = 5.0
# past the apogee of the example motor, at about 22 s
FLIGHT_TIME_PAST_APOGEE = 60.0
# loose bound, the example motor reaches about 2.2 km
MIN_APOGEE = 1000.0


@pytest.fixture(scope="module")
def simulated_motor() -> tuple[
    motors_models.SolidMotor, solid_results.SolidSimulationResult
]:
    motor, params = motor_builders.build_rocketpy_example_motor()
    return motor, run_simulation(motor, params)


@pytest.fixture(scope="module")
def simulated_biliquid_engine() -> tuple[
    motors_models.BiliquidEngine, biliquid_results.BiliquidSimulationResult
]:
    engine, params = motor_builders.build_1kn_biliquid_engine()
    return engine, run_simulation(engine, params)


@pytest.fixture(scope="module")
def biliquid_adapter(
    simulated_biliquid_engine,
) -> rocketpy_adapters.RocketPyMotorAdapter:
    engine, result = simulated_biliquid_engine
    return rocketpy_adapters.RocketPyMotorAdapter(
        motor=engine, simulation_result=result
    )


@pytest.fixture(scope="module")
def adapter(simulated_motor) -> rocketpy_adapters.RocketPyMotorAdapter:
    motor, result = simulated_motor
    return rocketpy_adapters.RocketPyMotorAdapter(motor=motor, simulation_result=result)


def _fly(
    adapter: rocketpy_adapters.RocketPyMotorAdapter,
    *,
    equations_of_motion: str,
    max_time: float,
) -> rocketpy.Flight:
    rocket = rocketpy.Rocket(
        radius=0.0508,
        mass=15.0,
        inertia=(6.0, 6.0, 0.035),
        power_off_drag=0.5,
        power_on_drag=0.5,
        center_of_mass_without_motor=0.0,
    )
    rocket.add_motor(adapter, position=-0.6)
    return rocketpy.Flight(
        rocket=rocket,
        environment=rocketpy.Environment(),
        rail_length=RAIL_LENGTH,
        inclination=85,
        heading=0,
        max_time=max_time,
        equations_of_motion=equations_of_motion,
    )


def _build_stub_simulation_result(
    propellant_inertia_tensor: np.ndarray,
) -> types.SimpleNamespace:
    """Return a stand-in result holding one inertia tensor at every time."""
    return types.SimpleNamespace(
        time=np.array([0.0, 1.0]),
        thrust=np.array([100.0, 100.0]),
        thrust_time=1.0,
        exit_pressure=np.array([1e5, 1e5]),
        propellant_moi=np.array([propellant_inertia_tensor] * 2),
    )


def test_missing_dry_mass_properties_raises_value_error() -> None:
    thrust_chamber = SolidMotorThrustChamberFactory.build(dry_mass_properties=None)
    motor = SolidMotorFactory.build(thrust_chamber=thrust_chamber)

    with pytest.raises(ValueError, match="requires dry mass properties"):
        rocketpy_adapters.RocketPyMotorAdapter(
            motor=motor, simulation_result=_build_stub_simulation_result(np.eye(3))
        )


def test_dry_mass_properties_are_forwarded() -> None:
    thrust_chamber = SolidMotorThrustChamberFactory.build(
        dry_mass=1.5,
        center_of_gravity_coordinate=(0.2, 0.0, 0.0),
        moment_of_inertia=(0.12, 0.12, 0.03),
    )
    motor = SolidMotorFactory.build(thrust_chamber=thrust_chamber)

    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=_build_stub_simulation_result(np.eye(3))
    )

    assert adapter.dry_mass == pytest.approx(1.5)
    assert adapter.center_of_dry_mass_position == pytest.approx(0.2)
    assert adapter.dry_I_11 == pytest.approx(0.12)
    assert adapter.dry_I_22 == pytest.approx(0.12)
    assert adapter.dry_I_33 == pytest.approx(0.03)


def test_propellant_inertia_maps_machwave_axes_onto_rocketpy_axes() -> None:
    # machwave (x axial, y, z) -> RocketPy (e_3, e_1, e_2)
    tensor = np.array(
        [
            [1.0, 4.0, 5.0],
            [4.0, 2.0, 6.0],
            [5.0, 6.0, 3.0],
        ]
    )

    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=SolidMotorFactory.build(),
        simulation_result=_build_stub_simulation_result(tensor),
    )

    assert adapter.propellant_I_11(0.0) == pytest.approx(2.0)
    assert adapter.propellant_I_22(0.0) == pytest.approx(3.0)
    assert adapter.propellant_I_33(0.0) == pytest.approx(1.0)
    assert adapter.propellant_I_12(0.0) == pytest.approx(6.0)
    assert adapter.propellant_I_13(0.0) == pytest.approx(4.0)
    assert adapter.propellant_I_23(0.0) == pytest.approx(5.0)


@pytest.mark.parametrize("dry_center_of_gravity", [0.35, 0.0])
def test_mass_properties_at_ignition_come_from_the_motor_and_result(
    dry_center_of_gravity,
) -> None:
    motor, params = motor_builders.build_rocketpy_example_motor(
        dry_center_of_gravity=dry_center_of_gravity
    )
    result = run_simulation(motor, params)
    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=result
    )
    dry_mass = motor.thrust_chamber.dry_mass_properties.dry_mass
    propellant_mass = result.initial_propellant_mass
    propellant_center_of_gravity = result.propellant_cog[0, 0]

    assert adapter.center_of_dry_mass_position == pytest.approx(dry_center_of_gravity)
    assert adapter.propellant_initial_mass == pytest.approx(propellant_mass)
    assert adapter.total_mass(0.0) == pytest.approx(dry_mass + propellant_mass)
    assert adapter.center_of_propellant_mass(0.0) == pytest.approx(
        propellant_center_of_gravity
    )
    assert adapter.center_of_mass(0.0) == pytest.approx(
        (
            dry_mass * dry_center_of_gravity
            + propellant_mass * propellant_center_of_gravity
        )
        / (dry_mass + propellant_mass)
    )


any_grain = pytest.mark.parametrize(
    "segments",
    [
        None,
        [
            StarGrainSegmentFactory.build(
                outer_diameter=0.085,
                length=0.150,
                number_of_points=5,
                point_length=0.03,
                point_width=0.01,
            )
        ]
        * 4,
        [
            BatesSegmentFactory.build(
                outer_diameter=0.085, core_diameter=0.035, length=0.150
            ),
            BatesSegmentFactory.build(
                outer_diameter=0.085, core_diameter=0.045, length=0.150
            ),
        ],
    ],
    ids=["identical_bates", "star", "mismatched_bates"],
)


@any_grain
def test_propellant_center_of_mass_and_inertia_come_from_the_result(segments) -> None:
    motor, params = motor_builders.build_rocketpy_example_motor(segments=segments)
    result = run_simulation(motor, params)
    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=result
    )
    mid_burn = len(result.time) // 2
    time = result.time[mid_burn]

    assert adapter.center_of_propellant_mass(time) == pytest.approx(
        result.propellant_cog[mid_burn, 0]
    )
    # RocketPy's e_3 is the motor axis, machwave's x
    assert adapter.propellant_I_33(time) == pytest.approx(
        result.propellant_moi[mid_burn, 0, 0]
    )
    assert adapter.propellant_I_11(time) == pytest.approx(
        result.propellant_moi[mid_burn, 1, 1]
    )


@any_grain
@pytest.mark.parametrize("equations_of_motion", ["standard", "solid_propulsion"])
def test_solid_motor_of_any_grain_flies_past_burnout(
    segments, equations_of_motion
) -> None:
    motor, params = motor_builders.build_rocketpy_example_motor(segments=segments)
    result = run_simulation(motor, params)
    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=result
    )

    flight = _fly(
        adapter,
        equations_of_motion=equations_of_motion,
        max_time=FLIGHT_TIME_PAST_BURNOUT,
    )

    assert adapter.burn_out_time < FLIGHT_TIME_PAST_BURNOUT
    assert flight.t_final == pytest.approx(FLIGHT_TIME_PAST_BURNOUT)
    assert flight.z(flight.t_final) > RAIL_LENGTH


def test_propellant_mass_matches_the_simulation(adapter) -> None:
    result = adapter.simulation_result

    assert adapter.propellant_mass(result.time) == pytest.approx(result.propellant_mass)


def test_integrated_mass_flow_rate_follows_the_propellant_mass(adapter) -> None:
    result = adapter.simulation_result
    mass_flow_rate = np.asarray(adapter.total_mass_flow_rate(result.time))
    time_steps = np.diff(result.time)

    integrated_mass_flow_rate = np.concatenate(
        ([0.0], np.cumsum((mass_flow_rate[1:] + mass_flow_rate[:-1]) / 2 * time_steps))
    )

    # central differences stay within one time step of mass change
    largest_mass_change_per_step = np.max(np.abs(np.diff(result.propellant_mass)))
    assert result.propellant_mass[0] + integrated_mass_flow_rate == pytest.approx(
        result.propellant_mass, abs=largest_mass_change_per_step
    )


def test_total_mass_at_burnout_equals_dry_mass(adapter) -> None:
    burn_out_time = adapter.burn_out_time
    dry_mass = adapter.motor.thrust_chamber.dry_mass_properties.dry_mass

    assert adapter.total_mass(burn_out_time) == pytest.approx(dry_mass)
    assert adapter.total_mass(burn_out_time + 1.0) == pytest.approx(dry_mass)
    assert adapter.total_mass_flow_rate(burn_out_time + 1.0) == pytest.approx(0.0)


@pytest.mark.parametrize("equations_of_motion", ["standard", "solid_propulsion"])
def test_flight_reaches_apogee(adapter, equations_of_motion) -> None:
    flight = _fly(
        adapter,
        equations_of_motion=equations_of_motion,
        max_time=FLIGHT_TIME_PAST_APOGEE,
    )

    assert adapter.burn_out_time < flight.apogee_time < FLIGHT_TIME_PAST_APOGEE
    assert flight.apogee > MIN_APOGEE


def test_a_tank_without_placement_raises(simulated_biliquid_engine) -> None:
    _, result = simulated_biliquid_engine
    feed_system = StackedTankPressureFedFeedSystemFactory.build(
        oxidizer_tank_placement=TankPlacementFactory.build()
    )

    with pytest.raises(ValueError, match="tank placement on every propellant line"):
        rocketpy_adapters.RocketPyMotorAdapter(
            motor=BiliquidEngineFactory.build(feed_system=feed_system),
            simulation_result=result,
        )


def test_a_result_without_propellant_center_of_mass_raises(
    simulated_biliquid_engine,
) -> None:
    engine, result = simulated_biliquid_engine
    unplaced_result = dataclasses.replace(
        result, propellant_cog=np.full_like(result.propellant_cog, np.nan)
    )

    with pytest.raises(ValueError, match="propellant center of mass, got NaN"):
        rocketpy_adapters.RocketPyMotorAdapter(
            motor=engine, simulation_result=unplaced_result
        )


def test_exhaust_velocity_comes_from_the_specific_impulse(biliquid_adapter) -> None:
    result = biliquid_adapter.simulation_result

    assert biliquid_adapter.exhaust_velocity(0.0) == pytest.approx(
        conversions.convert_specific_impulse_to_exhaust_velocity(
            result.specific_impulse
        )
    )


def test_biliquid_engine_center_of_mass_at_ignition_weighs_dry_and_propellant_mass(
    simulated_biliquid_engine, biliquid_adapter
) -> None:
    engine, result = simulated_biliquid_engine
    dry_mass_properties = engine.thrust_chamber.dry_mass_properties
    dry_mass = dry_mass_properties.dry_mass
    propellant_mass = result.initial_propellant_mass

    assert biliquid_adapter.center_of_mass(0.0) == pytest.approx(
        (
            dry_mass * dry_mass_properties.center_of_gravity_coordinate[0]
            + propellant_mass * result.propellant_cog[0, 0]
        )
        / (dry_mass + propellant_mass)
    )


@pytest.mark.parametrize("equations_of_motion", ["standard", "solid_propulsion"])
def test_biliquid_engine_flies_past_burnout(
    biliquid_adapter, equations_of_motion
) -> None:
    flight = _fly(
        biliquid_adapter,
        equations_of_motion=equations_of_motion,
        max_time=FLIGHT_TIME_PAST_BURNOUT,
    )

    assert biliquid_adapter.burn_out_time < FLIGHT_TIME_PAST_BURNOUT
    assert flight.t_final == pytest.approx(FLIGHT_TIME_PAST_BURNOUT)
    assert flight.z(flight.t_final) > RAIL_LENGTH


def test_biliquid_engine_propellant_mass_ends_at_the_residual(
    simulated_biliquid_engine, biliquid_adapter
) -> None:
    engine, result = simulated_biliquid_engine
    residual_propellant_mass = result.propellant_mass[-1]
    dry_mass = engine.thrust_chamber.dry_mass_properties.dry_mass
    burn_out_time = biliquid_adapter.burn_out_time

    assert residual_propellant_mass > 0.0
    assert biliquid_adapter.propellant_mass(burn_out_time) == pytest.approx(
        residual_propellant_mass
    )
    assert biliquid_adapter.total_mass(burn_out_time + 1.0) == pytest.approx(
        dry_mass + residual_propellant_mass
    )
    assert biliquid_adapter.total_mass_flow_rate(burn_out_time + 1.0) == pytest.approx(
        0.0
    )

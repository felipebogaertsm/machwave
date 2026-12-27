"""Tests for the RocketPy Motor adapter."""

import dataclasses
import types

import numpy as np
import pytest
import rocketpy
import scipy.integrate as integrate

import machwave.adapters.rocketpy as rocketpy_adapters
import machwave.models.grain as grain_models
import machwave.models.motors as motors_models
import machwave.simulation.biliquid.results as biliquid_results
from tests.factories import (
    BatesSegmentFactory,
    ConicalGrainSegmentFactory,
    DGrainSegmentFactory,
    MultiPortGrainSegmentFactory,
    RodAndTubeGrainSegmentFactory,
    SolidMotorFactory,
    SolidMotorThrustChamberFactory,
    StarGrainSegmentFactory,
    WagonWheelGrainSegmentFactory,
)
from tests.test_simulations import motor_builders
from tests.test_simulations.conftest import run_simulation

RAIL_LENGTH = 5.2
LAUNCH_INCLINATION = 85.0
LAUNCH_HEADING = 0.0
ROCKET_RADIUS = 0.0508
ROCKET_DRY_MASS = 15.0
ROCKET_INERTIA = (6.0, 6.0, 0.035)
ROCKET_DRAG_COEFFICIENT = 0.5
MOTOR_POSITION = -0.6
# past the burnout of every example motor
FLIGHT_TIME_PAST_BURNOUT = 5.0
# past the apogee of the example motor
FLIGHT_TIME_PAST_APOGEE = 60.0
# loose bound, well below the apogee of the example motor
MIN_APOGEE = 1000.0
# float round-off on a propellant mass of a few kilograms
ROUND_OFF_MASS = 1e-12

# the adapter passes values through, so only round-off separates them
ROUND_OFF_TOLERANCE = 1e-12

SEGMENT_OUTER_DIAMETER = 0.085
SEGMENT_LENGTH = 0.150
# short, so the three-dimensional fast marching map stays cheap
FAST_MARCHING_SEGMENT_LENGTH = 0.05

any_grain = pytest.mark.parametrize(
    "segments",
    [
        None,
        [
            StarGrainSegmentFactory.build(
                outer_diameter=SEGMENT_OUTER_DIAMETER,
                length=SEGMENT_LENGTH,
                number_of_points=5,
                point_length=0.03,
                point_width=0.01,
            )
        ]
        * 4,
        [
            BatesSegmentFactory.build(
                outer_diameter=SEGMENT_OUTER_DIAMETER,
                core_diameter=0.035,
                length=SEGMENT_LENGTH,
            ),
            BatesSegmentFactory.build(
                outer_diameter=SEGMENT_OUTER_DIAMETER,
                core_diameter=0.045,
                length=SEGMENT_LENGTH,
            ),
        ],
    ],
    ids=["identical_bates", "star", "mismatched_bates"],
)
fast_marching_grain = pytest.mark.parametrize(
    "segment_factory",
    [
        WagonWheelGrainSegmentFactory,
        ConicalGrainSegmentFactory,
        DGrainSegmentFactory,
        MultiPortGrainSegmentFactory,
        RodAndTubeGrainSegmentFactory,
    ],
)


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
def hybrid_adapter() -> rocketpy_adapters.RocketPyMotorAdapter:
    motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor(oxidizer_mass=0.03)
    return rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=run_simulation(motor, params)
    )


@pytest.fixture(scope="module")
def adapter() -> rocketpy_adapters.RocketPyMotorAdapter:
    motor, params = motor_builders.build_rocketpy_example_motor()
    return rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=run_simulation(motor, params)
    )


def _fly(
    adapter: rocketpy_adapters.RocketPyMotorAdapter,
    *,
    equations_of_motion: str,
    max_time: float,
) -> rocketpy.Flight:
    rocket = rocketpy.Rocket(
        radius=ROCKET_RADIUS,
        mass=ROCKET_DRY_MASS,
        inertia=ROCKET_INERTIA,
        power_off_drag=ROCKET_DRAG_COEFFICIENT,
        power_on_drag=ROCKET_DRAG_COEFFICIENT,
        center_of_mass_without_motor=0.0,
    )
    rocket.add_motor(adapter, position=MOTOR_POSITION)
    return rocketpy.Flight(
        rocket=rocket,
        environment=rocketpy.Environment(),
        rail_length=RAIL_LENGTH,
        inclination=LAUNCH_INCLINATION,
        heading=LAUNCH_HEADING,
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
        external_pressure=1e5,
        propellant_cog=np.zeros((2, 3)),
        propellant_moi=np.array([propellant_inertia_tensor] * 2),
    )


def _assert_propellant_center_of_mass_and_inertia_come_from_the_result(
    segments: list[grain_models.GrainSegment] | None,
) -> None:
    motor, params = motor_builders.build_rocketpy_example_motor(segments=segments)
    result = run_simulation(motor, params)
    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=result
    )
    mid_burn = len(result.time) // 2
    time = result.time[mid_burn]

    assert adapter.center_of_propellant_mass(time) == pytest.approx(
        result.propellant_cog[mid_burn, 0],
        rel=ROUND_OFF_TOLERANCE,
    )
    # RocketPy's e_3 is the motor axis, machwave's x
    assert adapter.propellant_I_33(time) == pytest.approx(
        result.propellant_moi[mid_burn, 0, 0],
        rel=ROUND_OFF_TOLERANCE,
    )
    assert adapter.propellant_I_11(time) == pytest.approx(
        result.propellant_moi[mid_burn, 1, 1],
        rel=ROUND_OFF_TOLERANCE,
    )


def test_missing_dry_mass_properties_raises_value_error() -> None:
    thrust_chamber = SolidMotorThrustChamberFactory.build(dry_mass_properties=None)
    motor = SolidMotorFactory.build(thrust_chamber=thrust_chamber)

    with pytest.raises(
        ValueError, match="requires the thrust chamber's dry mass properties"
    ):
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

    assert adapter.dry_mass == pytest.approx(1.5, rel=ROUND_OFF_TOLERANCE)
    assert adapter.center_of_dry_mass_position == pytest.approx(
        0.2, rel=ROUND_OFF_TOLERANCE
    )
    assert adapter.dry_I_11 == pytest.approx(0.12, rel=ROUND_OFF_TOLERANCE)
    assert adapter.dry_I_22 == pytest.approx(0.12, rel=ROUND_OFF_TOLERANCE)
    assert adapter.dry_I_33 == pytest.approx(0.03, rel=ROUND_OFF_TOLERANCE)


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

    assert adapter.propellant_I_11(0.0) == pytest.approx(2.0, rel=ROUND_OFF_TOLERANCE)
    assert adapter.propellant_I_22(0.0) == pytest.approx(3.0, rel=ROUND_OFF_TOLERANCE)
    assert adapter.propellant_I_33(0.0) == pytest.approx(1.0, rel=ROUND_OFF_TOLERANCE)
    assert adapter.propellant_I_12(0.0) == pytest.approx(6.0, rel=ROUND_OFF_TOLERANCE)
    assert adapter.propellant_I_13(0.0) == pytest.approx(4.0, rel=ROUND_OFF_TOLERANCE)
    assert adapter.propellant_I_23(0.0) == pytest.approx(5.0, rel=ROUND_OFF_TOLERANCE)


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

    assert adapter.center_of_dry_mass_position == pytest.approx(
        dry_center_of_gravity, rel=ROUND_OFF_TOLERANCE
    )
    assert adapter.propellant_initial_mass == pytest.approx(
        propellant_mass, rel=ROUND_OFF_TOLERANCE
    )
    assert adapter.total_mass(0.0) == pytest.approx(
        dry_mass + propellant_mass, rel=ROUND_OFF_TOLERANCE
    )
    assert adapter.center_of_propellant_mass(0.0) == pytest.approx(
        propellant_center_of_gravity,
        rel=ROUND_OFF_TOLERANCE,
    )
    assert adapter.center_of_mass(0.0) == pytest.approx(
        (
            dry_mass * dry_center_of_gravity
            + propellant_mass * propellant_center_of_gravity
        )
        / (dry_mass + propellant_mass),
        rel=ROUND_OFF_TOLERANCE,
    )


def test_thrust_is_unchanged_at_the_simulated_external_pressure() -> None:
    sea_level_pressure = rocketpy.Environment().pressure(0)
    motor, params = motor_builders.build_rocketpy_example_motor()
    params = dataclasses.replace(params, external_pressure=sea_level_pressure)
    result = run_simulation(motor, params)
    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=result
    )

    assert adapter.pressure_thrust(sea_level_pressure) == 0.0


@any_grain
def test_propellant_center_of_mass_and_inertia_come_from_the_result(segments) -> None:
    _assert_propellant_center_of_mass_and_inertia_come_from_the_result(segments)


@fast_marching_grain
def test_fast_marching_grain_propellant_mass_properties_come_from_the_result(
    segment_factory,
) -> None:
    segment = segment_factory.build(
        outer_diameter=SEGMENT_OUTER_DIAMETER, length=FAST_MARCHING_SEGMENT_LENGTH
    )
    _assert_propellant_center_of_mass_and_inertia_come_from_the_result([segment])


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
    mass_flow_rate = adapter.total_mass_flow_rate
    time = mass_flow_rate.x_array

    integrated_mass_flow_rate = integrate.cumulative_trapezoid(
        mass_flow_rate.y_array, time, initial=0.0
    )

    # the rate is the exact derivative of the interpolated mass, so only round-off
    assert adapter.propellant_initial_mass + integrated_mass_flow_rate == pytest.approx(
        adapter.propellant_mass(time), rel=0.0, abs=ROUND_OFF_MASS
    )


def test_total_mass_at_burnout_equals_dry_mass(adapter) -> None:
    burn_out_time = adapter.burn_out_time
    dry_mass = adapter.motor.thrust_chamber.dry_mass_properties.dry_mass

    # the simulated propellant mass ends at zero, so only round-off
    assert adapter.total_mass(burn_out_time) == pytest.approx(
        dry_mass, rel=0.0, abs=ROUND_OFF_MASS
    )
    assert adapter.total_mass(burn_out_time + 1.0) == pytest.approx(
        dry_mass, rel=0.0, abs=ROUND_OFF_MASS
    )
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


def test_mass_flow_rate_expels_the_initial_propellant_mass_by_burnout(adapter) -> None:
    result = adapter.simulation_result

    mass_flow_rate = np.array([adapter.mass_flow_rate(t) for t in result.time])
    total_mass_flow_rate = np.array(
        [adapter.total_mass_flow_rate(t) for t in result.time]
    )

    np.testing.assert_array_equal(mass_flow_rate, total_mass_flow_rate)
    assert np.all(mass_flow_rate <= 0.0)
    assert adapter.mass_flow_rate.integral(0.0, adapter.burn_out_time) == pytest.approx(
        -adapter.propellant_initial_mass, rel=ROUND_OFF_TOLERANCE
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


def test_exhaust_velocity_is_the_total_impulse_over_the_expelled_mass(
    biliquid_adapter,
) -> None:
    result = biliquid_adapter.simulation_result
    expelled_mass = result.initial_propellant_mass - result.propellant_mass[-1]

    assert result.propellant_mass[-1] > 0.0
    assert biliquid_adapter.exhaust_velocity(0.0) == pytest.approx(
        result.total_impulse / expelled_mass, rel=ROUND_OFF_TOLERANCE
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


@pytest.mark.parametrize("equations_of_motion", ["standard", "solid_propulsion"])
def test_hybrid_motor_with_a_placed_tank_flies_past_burnout(
    hybrid_adapter, equations_of_motion
) -> None:
    # the thrust of the small test motor does not lift the example rocket
    rocket = rocketpy.Rocket(
        radius=ROCKET_RADIUS,
        mass=0.5,
        inertia=(0.05, 0.05, 0.001),
        power_off_drag=ROCKET_DRAG_COEFFICIENT,
        power_on_drag=ROCKET_DRAG_COEFFICIENT,
        center_of_mass_without_motor=0.0,
    )
    rocket.add_motor(hybrid_adapter, position=-0.1)
    flight = rocketpy.Flight(
        rocket=rocket,
        environment=rocketpy.Environment(),
        rail_length=0.5,
        inclination=LAUNCH_INCLINATION,
        heading=LAUNCH_HEADING,
        max_time=3.0,
        equations_of_motion=equations_of_motion,
    )

    assert hybrid_adapter.burn_out_time < flight.t_final
    assert flight.z(hybrid_adapter.burn_out_time) > 0.5


def test_hybrid_motor_propellant_mass_ends_at_the_grain_left(hybrid_adapter) -> None:
    result = hybrid_adapter.simulation_result

    assert result.solid_mass[-1] > 0.0
    assert hybrid_adapter.propellant_mass(
        hybrid_adapter.burn_out_time
    ) == pytest.approx(result.solid_mass[-1])


def test_hybrid_motor_without_a_placed_tank_raises() -> None:
    motor, params = motor_builders.build_fluid_oxidizer_hybrid_motor(
        oxidizer_mass=0.01, is_tank_placed=False
    )
    result = run_simulation(motor, params)

    with pytest.raises(ValueError, match="propellant center of mass, got NaN"):
        rocketpy_adapters.RocketPyMotorAdapter(motor=motor, simulation_result=result)

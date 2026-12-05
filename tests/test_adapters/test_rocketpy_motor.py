"""Tests for the RocketPy Motor adapter."""

from types import SimpleNamespace

import numpy as np
import pytest
import rocketpy

import machwave.adapters.rocketpy as rocketpy_adapters
import machwave.models.motors as motors_models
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
# loose on purpose. The example motor reaches about 2.4 km above ground.
MIN_APOGEE_ABOVE_GROUND = 1000.0


@pytest.fixture(scope="module")
def simulated_motor() -> tuple[
    motors_models.SolidMotor, solid_results.SolidSimulationResult
]:
    motor, params = motor_builders.build_rocketpy_example_motor()
    return motor, run_simulation(motor, params)


@pytest.fixture(scope="module")
def adapter(simulated_motor) -> rocketpy_adapters.RocketPyMotorAdapter:
    motor, result = simulated_motor
    return rocketpy_adapters.RocketPyMotorAdapter(motor=motor, simulation_result=result)


def _fly(
    adapter: rocketpy_adapters.RocketPyMotorAdapter,
    *,
    equations_of_motion: str = "standard",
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
        max_time=2.0,
        equations_of_motion=equations_of_motion,
    )


def _stub_simulation_result() -> SimpleNamespace:
    """Return a stand-in result with the fields read to build the RocketPy motor."""
    time = np.array([0.0, 1.0])
    thrust = np.array([100.0, 100.0])
    return SimpleNamespace(
        time=time,
        thrust=thrust,
        thrust_time=1.0,
        exit_pressure=np.array([1e5, 1e5]),
    )


def _build_adapter_without_init(motor) -> rocketpy_adapters.RocketPyMotorAdapter:
    """Bypass __init__ so the test isolates the values passed to RocketPy."""
    adapter = rocketpy_adapters.RocketPyMotorAdapter.__new__(
        rocketpy_adapters.RocketPyMotorAdapter
    )
    adapter.motor = motor
    adapter.simulation_result = _stub_simulation_result()
    return adapter


def test_missing_dry_mass_properties_raises_value_error() -> None:
    thrust_chamber = SolidMotorThrustChamberFactory.build(dry_mass_properties=None)
    motor = SolidMotorFactory.build(thrust_chamber=thrust_chamber)
    adapter = _build_adapter_without_init(motor)

    with pytest.raises(ValueError, match="requires dry mass properties"):
        adapter._get_rocketpy_attributes()


def test_dry_mass_properties_are_forwarded() -> None:
    thrust_chamber = SolidMotorThrustChamberFactory.build(
        dry_mass=1.5,
        center_of_gravity_coordinate=(0.2, 0.0, 0.0),
        moment_of_inertia=(0.12, 0.12, 0.03),
    )
    motor = SolidMotorFactory.build(thrust_chamber=thrust_chamber)
    adapter = _build_adapter_without_init(motor)

    attrs = adapter._get_rocketpy_attributes()

    assert attrs["dry_mass"] == pytest.approx(1.5)
    assert attrs["center_of_dry_mass_position"] == pytest.approx(0.2)
    assert attrs["dry_inertia"] == pytest.approx((0.12, 0.12, 0.03))


def test_propellant_inertia_maps_machwave_axes_onto_rocketpy_axes() -> None:
    # machwave (x axial, y, z) -> RocketPy (e_3, e_1, e_2)
    tensor = np.array(
        [
            [1.0, 4.0, 5.0],
            [4.0, 2.0, 6.0],
            [5.0, 6.0, 3.0],
        ]
    )
    adapter = _build_adapter_without_init(SolidMotorFactory.build())
    adapter.simulation_result.propellant_moi = np.array([tensor, tensor])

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


@pytest.mark.parametrize(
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
@pytest.mark.parametrize("equations_of_motion", ["standard", "solid_propulsion"])
def test_solid_motor_of_any_grain_flies(segments, equations_of_motion) -> None:
    motor, params = motor_builders.build_rocketpy_example_motor(segments=segments)
    result = run_simulation(motor, params)
    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=result
    )

    flight = _fly(adapter, equations_of_motion=equations_of_motion)

    assert flight.z(flight.t_final) > RAIL_LENGTH


@pytest.fixture(scope="module")
def biliquid_engine_and_result():
    motor, params = motor_builders.build_1kn_biliquid_engine()
    return motor, run_simulation(motor, params)


def test_a_tank_without_placement_raises(biliquid_engine_and_result) -> None:
    _, result = biliquid_engine_and_result
    feed_system = StackedTankPressureFedFeedSystemFactory.build(
        oxidizer_tank_placement=TankPlacementFactory.build()
    )

    with pytest.raises(ValueError, match="tank placement.*'fuel'"):
        rocketpy_adapters.RocketPyMotorAdapter(
            motor=BiliquidEngineFactory.build(feed_system=feed_system),
            simulation_result=result,
        )


@pytest.mark.parametrize("equations_of_motion", ["standard", "solid_propulsion"])
def test_biliquid_engine_flies(biliquid_engine_and_result, equations_of_motion) -> None:
    motor, result = biliquid_engine_and_result
    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=result
    )

    flight = _fly(adapter, equations_of_motion=equations_of_motion)

    dry_mass_properties = motor.thrust_chamber.dry_mass_properties
    assert dry_mass_properties is not None
    dry_mass = dry_mass_properties.dry_mass
    propellant_mass = result.initial_propellant_mass
    assert adapter.center_of_mass(0.0) == pytest.approx(
        (
            dry_mass * dry_mass_properties.center_of_gravity_coordinate[0]
            + propellant_mass * result.propellant_cog[0, 0]
        )
        / (dry_mass + propellant_mass)
    )
    assert flight.z(flight.t_final) > RAIL_LENGTH


def test_biliquid_engine_propellant_mass_ends_at_the_residual(
    biliquid_engine_and_result,
) -> None:
    motor, result = biliquid_engine_and_result
    adapter = rocketpy_adapters.RocketPyMotorAdapter(
        motor=motor, simulation_result=result
    )
    residual_propellant_mass = result.propellant_mass[-1]
    expelled_propellant_mass = result.initial_propellant_mass - residual_propellant_mass

    assert residual_propellant_mass > 0.0
    assert adapter.total_mass_flow_rate.integral(
        0.0, result.thrust_time
    ) == pytest.approx(-expelled_propellant_mass)
    assert adapter.propellant_mass(result.thrust_time) == pytest.approx(
        residual_propellant_mass
    )
    assert adapter.propellant_mass(result.thrust_time + 1.0) == pytest.approx(
        residual_propellant_mass
    )


def test_propellant_mass_matches_the_simulation(adapter) -> None:
    result = adapter.simulation_result

    assert adapter.propellant_mass(result.time) == pytest.approx(result.propellant_mass)


def test_mass_flow_rate_integrates_to_the_expelled_propellant_mass(adapter) -> None:
    result = adapter.simulation_result

    expelled_mass = -adapter.total_mass_flow_rate.integral(
        result.time[0], result.time[-1]
    )

    assert expelled_mass == pytest.approx(
        result.propellant_mass[0] - result.propellant_mass[-1]
    )


def test_total_mass_at_burnout_equals_dry_mass(adapter) -> None:
    burn_out_time = adapter.burn_out_time
    dry_mass = adapter.motor.thrust_chamber.dry_mass_properties.dry_mass

    assert adapter.total_mass(burn_out_time) == pytest.approx(dry_mass)
    assert adapter.total_mass(burn_out_time + 1.0) == pytest.approx(dry_mass)
    assert adapter.total_mass_flow_rate(burn_out_time + 1.0) == pytest.approx(0.0)


@pytest.mark.parametrize("equations_of_motion", ["standard", "solid_propulsion"])
def test_flight_reaches_apogee(adapter, equations_of_motion) -> None:
    rocket = rocketpy.Rocket(
        radius=0.0508,
        mass=15.0,
        inertia=(6.0, 6.0, 0.035),
        power_off_drag=0.5,
        power_on_drag=0.5,
        center_of_mass_without_motor=0.0,
    )
    rocket.add_motor(adapter, position=-0.6)
    environment = rocketpy.Environment(
        latitude=32.99, longitude=-106.975, elevation=1400
    )
    environment.set_atmospheric_model(type="standard_atmosphere")

    flight = rocketpy.Flight(
        rocket=rocket,
        environment=environment,
        rail_length=5.2,
        inclination=85,
        heading=0,
        equations_of_motion=equations_of_motion,
    )

    assert flight.apogee_time > adapter.burn_out_time
    assert flight.apogee - environment.elevation > MIN_APOGEE_ABOVE_GROUND

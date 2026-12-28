"""Short burns of the 1 kN engine with its fuel heated in a regenerative jacket."""

import dataclasses

import CoolProp.CoolProp as CP
import numpy as np
import pytest

import machwave.models.feed_systems as feed_systems_models
import machwave.models.propellants.components as propellant_components
import tests.factories as factories
from tests.test_simulations import motor_builders
from tests.test_simulations.conftest import (
    assert_recorded_arrays_aligned,
    run_simulation,
)

SETPOINT_PRESSURES = {"oxidizer": 7.0e6, "fuel": 6.5e6}
FLUID_MASSES = {"oxidizer": 0.12, "fuel": 0.06}
JACKET_PRESSURE_DROP = 6e5
BLOWDOWN_JACKET_PRESSURE_DROP = 3e5


def set_fuel_non_equilibrium_factor(motor, non_equilibrium_factor):
    elements = motor.thrust_chamber.injector.elements
    elements["fuel"] = dataclasses.replace(
        elements["fuel"], non_equilibrium_factor=non_equilibrium_factor
    )


# heated fuel would flash below its 17.8 bar vapor pressure and hide its density effect
def run_engine(
    *,
    fuel_jacket=None,
    fuel_line_resistance=None,
    fuel_non_equilibrium_factor=np.inf,
):
    motor, params = motor_builders.build_1kn_biliquid_engine()
    set_fuel_non_equilibrium_factor(motor, fuel_non_equilibrium_factor)
    fuel_overrides = {
        "jacket": fuel_jacket,
        "resistance": fuel_line_resistance or feed_systems_models.lines.LOSSLESS_LINE,
    }
    motor.feed_system = feed_systems_models.PressureFedFeedSystem(
        [
            factories.PropellantLineFactory.build(
                name=name,
                role=line.role,
                tank=factories.RegulatedTankFactory.build(
                    fluid_name=line.tank.fluid_name,
                    volume=4.0e-4,
                    temperature=line.tank.temperature,
                    initial_fluid_mass=FLUID_MASSES[name],
                    regulator=factories.PressureRegulatorFactory.build(
                        setpoint_pressure=SETPOINT_PRESSURES[name]
                    ),
                ),
                **(fuel_overrides if name == "fuel" else {}),
            )
            for name, line in motor.feed_system.lines.items()
        ]
    )
    return run_simulation(motor, params)


def run_blowdown(*, coolant_temperature_rise):
    """Burn a stack whose fuel follows the falling nitrous oxide pressure."""
    motor, params = motor_builders.build_1kn_biliquid_engine()
    set_fuel_non_equilibrium_factor(motor, np.inf)
    lines = [
        factories.PropellantLineFactory.build(
            name="oxidizer",
            role=propellant_components.ComponentRole.OXIDIZER,
            tank=factories.TankFactory.build(
                volume=7.6e-5, temperature=300.0, initial_fluid_mass=0.0556
            ),
        ),
        factories.PropellantLineFactory.build(
            name="fuel",
            role=propellant_components.ComponentRole.FUEL,
            tank=factories.TankFactory.build(
                fluid_name="Ethanol",
                volume=4.0e-5,
                initial_fluid_mass=0.031,
                isothermal=True,
            ),
            jacket=factories.RegenerativeJacketSpecFactory.build(
                pressure_drop=BLOWDOWN_JACKET_PRESSURE_DROP,
                coolant_temperature_rise=coolant_temperature_rise,
            ),
        ),
    ]
    motor.feed_system = feed_systems_models.StackedTankPressureFedFeedSystem(
        lines, pressurizing_line="oxidizer", piston_loss=1e5
    )
    return run_simulation(motor, params)


@pytest.fixture(scope="module")
def plain_result():
    return run_engine(
        fuel_line_resistance=feed_systems_models.FixedPressureDrop(
            pressure_drop=JACKET_PRESSURE_DROP
        )
    )


@pytest.fixture(scope="module")
def heated_result():
    return run_engine(fuel_jacket=factories.RegenerativeJacketSpecFactory.build())


def test_a_negligible_temperature_rise_is_a_fixed_pressure_drop(plain_result):
    result = run_engine(
        fuel_jacket=factories.RegenerativeJacketSpecFactory.build(
            coolant_temperature_rise=1e-6
        )
    )
    # both feed at a constant tank pressure at this time. the jacket takes the fuel
    # density after the drop, 0.06 % below the tank density of the plain line
    time = 0.1

    assert np.interp(time, result.time, result.chamber_pressure) == pytest.approx(
        np.interp(time, plain_result.time, plain_result.chamber_pressure), rel=1e-3
    )
    assert result.chamber_pressure.max() == pytest.approx(
        plain_result.chamber_pressure.max(), rel=1e-3
    )


def test_the_heat_pickup_follows_the_fuel_flow(heated_result):
    outlet_pressure = SETPOINT_PRESSURES["fuel"] - JACKET_PRESSURE_DROP
    enthalpy_rise = CP.PropsSI(
        "H", "T", 448.15, "P", outlet_pressure, "Ethanol"
    ) - CP.PropsSI("H", "T", 298.15, "P", SETPOINT_PRESSURES["fuel"], "Ethanol")
    heat_pickup = heated_result.jacket_heat_pickup_per_line["fuel"]

    assert list(heated_result.jacket_heat_pickup_per_line) == ["fuel"]
    assert heat_pickup[0] > 0.0
    np.testing.assert_allclose(
        heat_pickup,
        heated_result.mass_flow_rate_per_line["fuel"] * enthalpy_rise,
        rtol=1e-9,
    )
    assert_recorded_arrays_aligned(heated_result)


def test_the_tank_records_stay_those_of_the_tank(heated_result):
    assert np.all(
        heated_result.tank_pressure_per_line["fuel"] == SETPOINT_PRESSURES["fuel"]
    )
    assert np.all(heated_result.tank_temperature_per_line["fuel"] == 298.15)


def test_lighter_fuel_raises_the_mixture_ratio(heated_result, plain_result):
    cold_density, heated_density = (
        CP.PropsSI("D", "T", temperature, "P", 5.9e6, "Ethanol")
        for temperature in (298.15, 448.15)
    )

    # same igniter and inlet pressures, so only the fuel density differs. the plain
    # line keeps the tank density, 0.06 % above the one at the inlet pressure
    assert heated_result.oxidizer_to_fuel_ratio[
        0
    ] / plain_result.oxidizer_to_fuel_ratio[0] == pytest.approx(
        np.sqrt(cold_density / heated_density), rel=1e-3
    )


def test_a_line_without_a_jacket_records_no_heat_pickup(plain_result):
    assert plain_result.jacket_heat_pickup_per_line == {}


def test_the_combustion_takes_the_enthalpy_at_the_jacket_outlet(heated_result):
    motor, _ = motor_builders.build_1kn_biliquid_engine()
    fuel = propellant_components.ComponentRole.FUEL
    heat_per_mass = (
        heated_result.jacket_heat_pickup_per_line["fuel"][0]
        / heated_result.mass_flow_rate_per_line["fuel"][0]
    )
    conditions = dict(
        chamber_pressure=heated_result.chamber_pressure[0],
        expansion_ratio=motor.thrust_chamber.nozzle.expansion_ratio,
        mixture_ratio=heated_result.oxidizer_to_fuel_ratio[0],
    )
    heated_propellant = motor.propellant.get_heated_propellant({fuel: heat_per_mass})

    cold, heated = (
        propellant.evaluate(**conditions).ideal_characteristic_velocity
        for propellant in (motor.propellant, heated_propellant)
    )
    assert heated > cold
    assert heated_result.ideal_characteristic_velocity[0] == pytest.approx(
        heated, rel=1e-9
    )


def test_a_coolant_that_boils_stops_the_simulation():
    # ethanol saturates near 511 K at the 59 bar outlet
    with pytest.raises(ValueError, match="line 'fuel' boils in its jacket"):
        run_engine(
            fuel_jacket=factories.RegenerativeJacketSpecFactory.build(
                coolant_temperature_rise=215.0
            )
        )


def test_heated_fuel_flashes_only_below_its_vapor_pressure(heated_result):
    flashing_result = run_engine(
        fuel_jacket=factories.RegenerativeJacketSpecFactory.build(),
        fuel_non_equilibrium_factor=1.0,
    )
    flashing_flow, incompressible_flow = (
        result.mass_flow_rate_per_line["fuel"]
        for result in (flashing_result, heated_result)
    )

    # the igniter starts the chamber at 10 bar, below the 17.8 bar vapor pressure
    assert flashing_flow[0] < 0.99 * incompressible_flow[0]
    # the chamber then settles at 38 bar in both runs
    assert np.interp(0.01, flashing_result.time, flashing_flow) == pytest.approx(
        np.interp(0.01, heated_result.time, incompressible_flow), rel=1e-6
    )


def test_a_blowdown_heats_the_fuel_from_its_falling_tank_pressure():
    result = run_blowdown(coolant_temperature_rise=50.0)
    tank_pressure = result.tank_pressure_per_line["fuel"]
    enthalpy_rise = CP.PropsSI(
        "H", "T", 348.15, "P", tank_pressure - BLOWDOWN_JACKET_PRESSURE_DROP, "Ethanol"
    ) - CP.PropsSI("H", "T", 298.15, "P", tank_pressure, "Ethanol")

    assert tank_pressure[-1] < 0.5 * tank_pressure[0]
    assert result.fluid_mass_per_line["fuel"][-1] == 0.0
    np.testing.assert_allclose(
        result.jacket_heat_pickup_per_line["fuel"],
        result.mass_flow_rate_per_line["fuel"] * enthalpy_rise,
        rtol=1e-9,
    )


def test_a_blowdown_can_boil_the_coolant_before_the_tank_empties():
    # ethanol at 418.15 K boils at 8.6 bar. the jacket outlet starts at 57 bar
    with pytest.raises(ValueError, match=r"'fuel' boils in its jacket.*418\.15 K"):
        run_blowdown(coolant_temperature_rise=120.0)

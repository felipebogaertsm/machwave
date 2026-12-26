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


def run_engine(*, fuel_jacket=None, fuel_line_resistance=None):
    motor, params = motor_builders.build_1kn_biliquid_engine()
    # the heated fuel would flash below 21 bar and hide the effect of its density
    elements = motor.thrust_chamber.injector.elements
    elements["fuel"] = dataclasses.replace(
        elements["fuel"], non_equilibrium_factor=np.inf
    )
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
    heated_propellant = motor.propellant.get_heated_propellant(
        {fuel: heat_per_mass * CP.PropsSI("M", "Ethanol")}
    )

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

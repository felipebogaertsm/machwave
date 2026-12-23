"""A full burn of the 1 kN engine with both tanks held by ideal regulators."""

import io

import CoolProp.CoolProp as CP
import numpy as np
import pytest

import machwave.models.feed_systems as feed_systems_models
import tests.factories as factories
from tests.test_simulations import motor_builders
from tests.test_simulations.conftest import (
    assert_recorded_arrays_aligned,
    run_simulation,
)

# both above the 58.9 bar the nitrous oxide saturates at, at 300 K
SETPOINT_PRESSURES = {"oxidizer": 7.0e6, "fuel": 6.5e6}
PRESSURANT_NAMES = {"oxidizer": "Nitrogen", "fuel": "Helium"}
DELIVERY_TEMPERATURE = 293.15


def build_regulated_engine():
    motor, params = motor_builders.build_1kn_biliquid_engine()
    motor.feed_system = feed_systems_models.PressureFedFeedSystem(
        [
            feed_systems_models.PropellantLine(
                name=name,
                role=line.role,
                tank=factories.RegulatedTankFactory.build(
                    fluid_name=line.tank.fluid_name,
                    volume=4.0e-3,
                    temperature=line.tank.temperature,
                    initial_fluid_mass=line.tank.initial_fluid_mass,
                    regulator=factories.IdealPressureRegulatorFactory.build(
                        setpoint_pressure=SETPOINT_PRESSURES[name],
                        supply=factories.UnlimitedPressurantSupplyFactory.build(
                            pressurant_name=PRESSURANT_NAMES[name],
                            delivery_temperature=DELIVERY_TEMPERATURE,
                        ),
                    ),
                ),
                resistance=line.resistance,
            )
            for name, line in motor.feed_system.lines.items()
        ]
    )
    return motor, params


@pytest.fixture(scope="module")
def motor_and_result():
    motor, params = build_regulated_engine()
    return motor, run_simulation(motor, params)


def test_the_burn_ends_when_a_tank_runs_out(motor_and_result):
    _, result = motor_and_result

    assert result.end_burn
    assert min(result.final_fluid_mass_per_line.values()) == pytest.approx(
        0.0, abs=1e-9
    )
    assert_recorded_arrays_aligned(result)


@pytest.mark.parametrize("name", ["oxidizer", "fuel"])
def test_the_tank_pressure_holds_at_its_setpoint(motor_and_result, name):
    _, result = motor_and_result

    assert np.all(result.tank_pressure_per_line[name] == SETPOINT_PRESSURES[name])


@pytest.mark.parametrize("name", ["oxidizer", "fuel"])
def test_the_pressurant_fills_the_liquid_volume_drained(motor_and_result, name):
    motor, result = motor_and_result
    tank = motor.feed_system.lines[name].tank
    pressure = SETPOINT_PRESSURES[name]
    liquid_density = CP.PropsSI(
        "D", "T", tank.temperature, "P", pressure, tank.fluid_name
    )
    pressurant_density = CP.PropsSI(
        "D", "T", DELIVERY_TEMPERATURE, "P", pressure, PRESSURANT_NAMES[name]
    )

    fluid_mass = result.fluid_mass_per_line[name]
    volume_drained = (fluid_mass[0] - fluid_mass) / liquid_density

    assert volume_drained[-1] > 0.0
    # round-off summed over the steps of the burn
    np.testing.assert_allclose(
        result.pressurant_mass_per_line[name],
        pressurant_density * volume_drained,
        rtol=1e-9,
        atol=1e-12,
    )


def test_an_unlimited_supply_never_stops_holding_the_setpoint(motor_and_result):
    _, result = motor_and_result

    assert np.all(np.isnan(list(result.regulation_end_time_per_line.values())))
    assert result.pressurant_tank_pressure_per_line == {}


def test_the_report_gives_the_pressurant_used(motor_and_result):
    _, result = motor_and_result
    report = io.StringIO()

    result.report(file=report)

    pressurant_section = report.getvalue().split("PRESSURANT USED (kg)")[1]
    for name in ("oxidizer", "fuel"):
        assert f"{result.pressurant_mass_per_line[name][-1]:.4f}" in pressurant_section

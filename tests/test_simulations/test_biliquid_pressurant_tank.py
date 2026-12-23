"""A short burn of the 1 kN engine with one pressurant tank for both propellants."""

import io

import numpy as np
import pytest

import machwave.models.feed_systems as feed_systems_models
import tests.factories as factories
from tests.test_simulations import motor_builders
from tests.test_simulations.conftest import (
    assert_recorded_arrays_aligned,
    run_simulation,
)

SETPOINT_PRESSURES = {"oxidizer": 7.0e6, "fuel": 6.8e6}
# at 280 K the nitrous oxide saturates at 36 bar, well below the setpoint
TANK_TEMPERATURE = 280.0
# part of the full propellant load, which keeps the burn short
LOAD_FRACTION = 0.1
# ten times the tolerance of the pressurant root find
PRESSURE_TOLERANCE = 1e-8


def build_pressurant_tank_fed_engine(pressurant_tank, **coefficients):
    motor, params = motor_builders.build_1kn_biliquid_engine()
    motor.feed_system = feed_systems_models.PressureFedFeedSystem(
        [
            feed_systems_models.PropellantLine(
                name=name,
                role=line.role,
                tank=factories.RegulatedTankFactory.build(
                    fluid_name=line.tank.fluid_name,
                    volume=4.0e-3 * LOAD_FRACTION,
                    temperature=TANK_TEMPERATURE,
                    initial_fluid_mass=line.tank.initial_fluid_mass * LOAD_FRACTION,
                    regulator=factories.PressureRegulatorFactory.build(
                        setpoint_pressure=SETPOINT_PRESSURES[name],
                        supply=pressurant_tank,
                        **coefficients,
                    ),
                ),
                resistance=line.resistance,
            )
            for name, line in motor.feed_system.lines.items()
        ]
    )
    return motor, params


def run_with_pressurant_tank(volume, **coefficients):
    pressurant_tank = factories.PressurantTankFactory.build(volume=volume)
    return pressurant_tank, run_simulation(
        *build_pressurant_tank_fed_engine(pressurant_tank, **coefficients)
    )


@pytest.fixture(scope="module")
def small_pressurant_tank_and_result():
    return run_with_pressurant_tank(2.0e-3 * LOAD_FRACTION)


@pytest.fixture(scope="module")
def large_pressurant_tank_result():
    return run_with_pressurant_tank(1.0e-2 * LOAD_FRACTION)[1]


def test_the_burn_ends_when_a_tank_runs_out(small_pressurant_tank_and_result):
    _, result = small_pressurant_tank_and_result

    assert result.end_burn
    assert min(result.final_fluid_mass_per_line.values()) == pytest.approx(
        0.0, abs=1e-9
    )
    assert_recorded_arrays_aligned(result)


@pytest.mark.parametrize("name", ["oxidizer", "fuel"])
def test_the_tank_holds_its_setpoint_until_the_pressurant_tank_reaches_it(
    small_pressurant_tank_and_result, name
):
    _, result = small_pressurant_tank_and_result
    setpoint_pressure = SETPOINT_PRESSURES[name]
    tank_pressure = result.tank_pressure_per_line[name]
    end_time = result.regulation_end_time_per_line[name]
    has_ended = result.time >= end_time

    assert 0.0 < end_time < result.burn_time
    assert np.all(tank_pressure[~has_ended] == setpoint_pressure)
    assert np.all(tank_pressure[has_ended] < setpoint_pressure)


def test_each_tank_falls_with_the_pressurant_tank_and_loses_no_gas_to_it(
    small_pressurant_tank_and_result,
):
    _, result = small_pressurant_tank_and_result
    outlet_pressures = {
        name: np.minimum(
            setpoint_pressure, result.pressurant_tank_pressure_per_line[name]
        )
        for name, setpoint_pressure in SETPOINT_PRESSURES.items()
    }

    np.testing.assert_allclose(
        result.tank_pressure_per_line["oxidizer"],
        outlet_pressures["oxidizer"],
        rtol=PRESSURE_TOLERANCE,
    )
    # the fuel volume drains slower, so its gas expands slower than the pressurant tank
    assert np.all(
        result.tank_pressure_per_line["fuel"]
        >= outlet_pressures["fuel"] * (1 - PRESSURE_TOLERANCE)
    )
    for pressurant_mass in result.pressurant_mass_per_line.values():
        assert np.all(np.diff(pressurant_mass) >= 0.0)


def test_both_lines_report_the_pressurant_tank_they_share(
    small_pressurant_tank_and_result,
):
    pressurant_tank, result = small_pressurant_tank_and_result
    delivered = sum(result.pressurant_mass_per_line.values())
    states = [pressurant_tank.get_state(mass) for mass in delivered]

    # round-off in the sum over both lines
    for name in SETPOINT_PRESSURES:
        np.testing.assert_allclose(
            result.pressurant_tank_pressure_per_line[name],
            [state.pressure for state in states],
            rtol=1e-12,
        )
        np.testing.assert_allclose(
            result.pressurant_tank_temperature_per_line[name],
            [state.temperature for state in states],
            rtol=1e-12,
        )


def test_a_large_pressurant_tank_holds_the_setpoint_for_the_whole_burn(
    large_pressurant_tank_result,
):
    for name, setpoint_pressure in SETPOINT_PRESSURES.items():
        assert np.isnan(large_pressurant_tank_result.regulation_end_time_per_line[name])
        assert np.all(
            large_pressurant_tank_result.tank_pressure_per_line[name]
            == setpoint_pressure
        )


def test_the_droop_and_the_supply_pressure_set_the_tank_pressure():
    droop_coefficient = 5.0e6
    supply_pressure_coefficient = 0.01
    _, result = run_with_pressurant_tank(
        2.0e-3 * LOAD_FRACTION,
        droop_coefficient=droop_coefficient,
        supply_pressure_coefficient=supply_pressure_coefficient,
    )

    for name, setpoint_pressure in SETPOINT_PRESSURES.items():
        supply_pressure = result.pressurant_tank_pressure_per_line[name]
        flow = np.diff(result.pressurant_mass_per_line[name]) / np.diff(result.time)
        regulated_pressure = (
            setpoint_pressure
            - droop_coefficient * flow
            + supply_pressure_coefficient * (supply_pressure[0] - supply_pressure[1:])
        )
        tank_pressure = result.tank_pressure_per_line[name][1:]
        is_regulating = result.time[1:] < result.regulation_end_time_per_line[name]
        is_flowing = is_regulating & (flow > 0.0)

        # the droop alone is not the end of regulation
        assert np.any(tank_pressure[is_regulating] < 0.98 * setpoint_pressure)
        assert np.count_nonzero(is_flowing) > 0.9 * np.count_nonzero(is_regulating)
        np.testing.assert_allclose(
            tank_pressure[is_flowing],
            regulated_pressure[is_flowing],
            rtol=PRESSURE_TOLERANCE,
        )
        assert np.isfinite(result.regulation_end_time_per_line[name])


def test_the_report_gives_when_regulation_ends(
    small_pressurant_tank_and_result, large_pressurant_tank_result
):
    def get_section(result):
        report = io.StringIO()
        result.report(file=report)
        return report.getvalue().split("END OF REGULATION (s)")[1]

    _, result = small_pressurant_tank_and_result
    section = get_section(result)
    for name in SETPOINT_PRESSURES:
        assert f"{result.regulation_end_time_per_line[name]:.4f}" in section
    assert "held for the whole run" in get_section(large_pressurant_tank_result)

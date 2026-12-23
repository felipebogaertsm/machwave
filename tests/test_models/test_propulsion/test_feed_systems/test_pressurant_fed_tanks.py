"""Regulated tanks drained from a pressurant tank, without an engine."""

import dataclasses
import itertools
import math

import CoolProp.CoolProp as CP
import pytest

import machwave.models.feed_systems as feed_systems_models
import machwave.models.propellants as propellants_models
from tests.factories import (
    PressurantTankFactory,
    PressureRegulatorFactory,
    PropellantLineFactory,
    RegulatedTankFactory,
    UnlimitedPressurantSupplyFactory,
)

TEMPERATURE = 293.15
# ten times the tolerance of the pressurant root find
PRESSURE_TOLERANCE = 1e-8
TIME_STEP = 0.01
ROLES = {
    "oxidizer": propellants_models.ComponentRole.OXIDIZER,
    "fuel": propellants_models.ComponentRole.FUEL,
}


def get_ethanol_density(pressure):
    return CP.PropsSI("D", "T", TEMPERATURE, "P", pressure, "Ethanol")


def build_feed_system(
    supplies, setpoint_pressures, *, volume=4.0e-3, ullage=4.0e-4, **coefficients
):
    """Feed system of ethanol tanks, each with the same initial ullage volume."""
    return feed_systems_models.PressureFedFeedSystem(
        [
            PropellantLineFactory.build(
                name=name,
                role=ROLES[name],
                tank=RegulatedTankFactory.build(
                    fluid_name="Ethanol",
                    volume=volume,
                    temperature=TEMPERATURE,
                    initial_fluid_mass=(volume - ullage)
                    * get_ethanol_density(setpoint_pressure),
                    regulator=PressureRegulatorFactory.build(
                        setpoint_pressure=setpoint_pressure,
                        supply=supplies[name],
                        **coefficients,
                    ),
                ),
            )
            for name, setpoint_pressure in setpoint_pressures.items()
        ]
    )


def drain(feed_system, *, drained_fractions, step_count, time_step=TIME_STEP):
    """Line states after every step of a drain at a constant rate."""
    line_states = {name: line.initial_state for name, line in feed_system.lines.items()}
    mass_drained = {
        name: drained_fractions[name] * state.fluid_mass / step_count
        for name, state in line_states.items()
    }
    history = [line_states]
    for _ in range(step_count):
        line_states = feed_system.get_drained_line_states(
            line_states, mass_drained, time_step=time_step
        )
        history.append(line_states)
    return history


def get_pressures(feed_system, history, name):
    return [
        feed_system.get_tank_states(line_states)[name].pressure
        for line_states in history
    ]


@pytest.mark.parametrize("pressurant_name", ["Nitrogen", "Helium"])
def test_the_tank_holds_its_setpoint_then_falls_with_the_pressurant_tank(
    pressurant_name,
):
    setpoint_pressure = 7.0e6
    pressurant_tank = PressurantTankFactory.build(
        pressurant_name=pressurant_name, volume=1.0e-3
    )
    feed_system = build_feed_system(
        {"fuel": pressurant_tank}, {"fuel": setpoint_pressure}
    )

    history = drain(feed_system, drained_fractions={"fuel": 0.9}, step_count=50)

    tank_pressures = get_pressures(feed_system, history, "fuel")
    pressurant_tank_pressures = [
        pressurant_tank.get_state(line_states["fuel"].pressurant_mass).pressure
        for line_states in history
    ]
    assert tank_pressures == pytest.approx(
        [min(setpoint_pressure, pressure) for pressure in pressurant_tank_pressures],
        rel=PRESSURE_TOLERANCE,
    )
    assert (
        pressurant_tank_pressures[0] > setpoint_pressure > pressurant_tank_pressures[-1]
    )
    assert sorted(pressurant_tank_pressures, reverse=True) == pressurant_tank_pressures


@pytest.mark.parametrize("pressurant_name", ["Nitrogen", "Helium"])
def test_an_expansion_below_the_setpoint_converges_to_one_constant_entropy_expansion(
    pressurant_name,
):
    # with the setpoint just under the pressurant tank pressure and no ullage at the
    # start, all the gas expands from the first volume into both at one entropy
    pressurant_tank = PressurantTankFactory.build(
        pressurant_name=pressurant_name, initial_pressure=2.0e7, volume=4.0e-3
    )
    setpoint_pressure = pressurant_tank.initial_pressure * (1.0 - 1.0e-9)
    volume_drained = 2.0e-3
    feed_system = build_feed_system(
        {"fuel": pressurant_tank},
        {"fuel": setpoint_pressure},
        volume=volume_drained,
        ullage=1.0e-12,
    )
    loaded = (
        "T",
        pressurant_tank.initial_temperature,
        "P",
        pressurant_tank.initial_pressure,
    )
    expected_pressure = CP.PropsSI(
        "P",
        "D",
        pressurant_tank.loaded_mass / (pressurant_tank.volume + volume_drained),
        "S",
        CP.PropsSI("S", *loaded, pressurant_name),
        pressurant_name,
    )

    errors = []
    for step_count in (20, 40, 80, 160):
        history = drain(
            feed_system,
            drained_fractions={"fuel": 1.0 - 1e-12},
            step_count=step_count,
        )
        pressure = get_pressures(feed_system, history, "fuel")[-1]
        errors.append(abs(pressure - expected_pressure))

    orders = [
        math.log2(coarse / fine)
        for coarse, fine in zip(errors[:-1], errors[1:], strict=True)
    ]
    # the step is first order, and the finest of the four is within 0.1% of the end
    assert orders == pytest.approx([1.0] * 3, abs=0.1)
    assert errors[-1] < 1e-3 * expected_pressure


def test_one_pressurant_tank_feeds_two_propellant_tanks_at_their_own_setpoints():
    setpoint_pressures = {"oxidizer": 7.0e6, "fuel": 5.0e6}
    pressurant_tank = PressurantTankFactory.build(volume=2.0e-3)
    feed_system = build_feed_system(
        {"oxidizer": pressurant_tank, "fuel": pressurant_tank}, setpoint_pressures
    )

    history = drain(
        feed_system, drained_fractions={"oxidizer": 0.9, "fuel": 0.9}, step_count=50
    )

    pressures = {
        name: get_pressures(feed_system, history, name) for name in setpoint_pressures
    }
    first_step_below = {
        name: next(
            step
            for step, pressure in enumerate(pressures[name])
            if pressure < setpoint_pressures[name]
        )
        for name in setpoint_pressures
    }
    assert first_step_below["oxidizer"] < first_step_below["fuel"]
    assert pressures["oxidizer"][-1] == pytest.approx(
        pressures["fuel"][-1], rel=PRESSURE_TOLERANCE
    )

    # the gas both tanks took is the gas the pressurant tank lost
    delivered = sum(state.pressurant_mass for state in history[-1].values())
    assert pressurant_tank.get_state(delivered).pressure == pytest.approx(
        pressures["fuel"][-1], rel=PRESSURE_TOLERANCE
    )


def test_separate_pressurant_tanks_do_not_affect_each_other():
    setpoint_pressures = {"oxidizer": 7.0e6, "fuel": 7.0e6}
    # equal pressurant tanks, but two of them
    supplies = {name: PressurantTankFactory.build(volume=1.0e-3) for name in ROLES}
    feed_system = build_feed_system(supplies, setpoint_pressures)

    history = drain(
        feed_system, drained_fractions={"oxidizer": 0.9, "fuel": 0.0}, step_count=20
    )

    assert get_pressures(feed_system, history, "oxidizer")[-1] < 7.0e6
    assert get_pressures(feed_system, history, "fuel") == [7.0e6] * 21
    assert history[-1]["fuel"].pressurant_mass == 0.0


@pytest.mark.parametrize(
    ("pressurant_name", "pressurant_tank_volume", "drained_fraction", "step_count"),
    # the gas a step would take at the starting pressure is more than the pressurant
    # tank holds, or condenses what is left
    [
        ("Helium", 1.0e-4, 0.9, 5),
        ("Nitrogen", 3.0e-4, 0.9, 5),
        ("Argon", 1.0e-3, 0.589, 36),
    ],
)
def test_a_step_that_nearly_empties_the_pressurant_tank_is_solved(
    pressurant_name, pressurant_tank_volume, drained_fraction, step_count
):
    pressurant_tank = PressurantTankFactory.build(
        pressurant_name=pressurant_name, volume=pressurant_tank_volume
    )
    feed_system = build_feed_system({"fuel": pressurant_tank}, {"fuel": 7.0e6})

    history = drain(
        feed_system, drained_fractions={"fuel": drained_fraction}, step_count=step_count
    )

    final_state = history[-1]["fuel"]
    # what is left is a small part of the draw, which scales up the solver tolerance
    assert final_state.ullage_pressure == pytest.approx(
        pressurant_tank.get_state(final_state.pressurant_mass).pressure,
        rel=100 * PRESSURE_TOLERANCE,
    )


def test_a_pressurant_tank_whose_gas_condenses_stops_the_drain():
    # argon from 300 bar and 250 K is close to its dew line at the setpoint
    pressurant_tank = PressurantTankFactory.build(
        pressurant_name="Argon", volume=2.0e-4, initial_temperature=250.0
    )
    feed_system = build_feed_system({"fuel": pressurant_tank}, {"fuel": 7.0e6})

    with pytest.raises(ValueError, match="condenses"):
        drain(feed_system, drained_fractions={"fuel": 0.9}, step_count=50)


# a tank full to the brim has no ullage gas to hold the pressure
@pytest.mark.parametrize("ullage", [4.0e-4, 0.0])
def test_no_gas_flows_back_from_a_tank_that_stops_draining(ullage):
    pressurant_tank = PressurantTankFactory.build(volume=1.0e-3)
    feed_system = build_feed_system(
        {"oxidizer": pressurant_tank, "fuel": pressurant_tank},
        {"oxidizer": 7.0e6, "fuel": 7.0e6},
        ullage=ullage,
    )

    history = drain(
        feed_system, drained_fractions={"oxidizer": 0.9, "fuel": 0.0}, step_count=20
    )

    # the pressurant tank falls past the tank that keeps its liquid
    assert get_pressures(feed_system, history, "oxidizer")[-1] < 6.0e6
    assert get_pressures(feed_system, history, "fuel") == [7.0e6] * 21


def test_a_tank_that_falls_to_its_saturation_pressure_stops_the_drain():
    # nitrous oxide saturates at 50.6 bar at 293.15 K
    line = PropellantLineFactory.build(
        tank=RegulatedTankFactory.build(
            volume=4.0e-3,
            temperature=TEMPERATURE,
            initial_fluid_mass=2.5,
            regulator=PressureRegulatorFactory.build(
                supply=PressurantTankFactory.build(volume=5.0e-4)
            ),
        )
    )
    feed_system = feed_systems_models.PressureFedFeedSystem([line])
    history = drain(feed_system, drained_fractions={"oxidizer": 0.95}, step_count=50)

    with pytest.raises(ValueError, match="saturation pressure of N2O"):
        get_pressures(feed_system, history, "oxidizer")


def test_the_regulator_rejects_a_pressurant_tank_at_its_setpoint():
    with pytest.raises(ValueError, match="must be below the initial pressure"):
        PressureRegulatorFactory.build(
            supply=PressurantTankFactory.build(initial_pressure=7.0e6)
        )


def test_the_tank_pressure_follows_the_droop_and_the_supply_pressure():
    setpoint_pressures = {"oxidizer": 7.0e6, "fuel": 5.0e6}
    droop_coefficient = 3.0e6
    supply_pressure_coefficient = 0.02
    pressurant_tank = PressurantTankFactory.build(volume=2.0e-3)
    feed_system = build_feed_system(
        dict.fromkeys(ROLES, pressurant_tank),
        setpoint_pressures,
        droop_coefficient=droop_coefficient,
        supply_pressure_coefficient=supply_pressure_coefficient,
    )

    history = drain(
        feed_system, drained_fractions={"oxidizer": 0.9, "fuel": 0.6}, step_count=50
    )

    supply_pressures = [
        pressurant_tank.get_state(
            sum(state.pressurant_mass for state in line_states.values())
        ).pressure
        for line_states in history
    ]
    for name, setpoint_pressure in setpoint_pressures.items():
        delivered = [line_states[name].pressurant_mass for line_states in history]
        flows = [
            (end - start) / TIME_STEP
            for start, end in zip(delivered[:-1], delivered[1:], strict=True)
        ]
        # the first step falls from the setpoint on the ullage gas alone
        assert flows[0] < flows[1]
        regulated_pressures = [
            setpoint_pressure
            - droop_coefficient * flow
            + supply_pressure_coefficient * (supply_pressures[0] - supply_pressure)
            for flow, supply_pressure in zip(flows, supply_pressures[1:], strict=True)
        ]
        is_flowing = [flow > 0.0 for flow in flows]
        pressures = get_pressures(feed_system, history, name)[1:]
        assert sum(is_flowing) > 30
        assert list(itertools.compress(pressures, is_flowing)) == pytest.approx(
            list(
                itertools.compress(
                    map(min, regulated_pressures, supply_pressures[1:]), is_flowing
                )
            ),
            rel=PRESSURE_TOLERANCE,
        )


def test_the_tank_pressure_rises_as_the_supply_pressure_falls():
    pressurant_tank = PressurantTankFactory.build(volume=1.0e-2)
    feed_system = build_feed_system(
        {"fuel": pressurant_tank}, {"fuel": 7.0e6}, supply_pressure_coefficient=0.02
    )

    history = drain(feed_system, drained_fractions={"fuel": 0.9}, step_count=20)

    pressures = get_pressures(feed_system, history, "fuel")
    supply_pressure = pressurant_tank.get_state(
        history[-1]["fuel"].pressurant_mass
    ).pressure
    assert pressures == sorted(pressures)
    assert pressures[-1] == pytest.approx(
        7.0e6 + 0.02 * (pressurant_tank.initial_pressure - supply_pressure),
        rel=PRESSURE_TOLERANCE,
    )


def test_the_tank_recovers_its_setpoint_at_first_order_once_the_flow_stops():
    # the ullage fills through the droop, so the gap to the setpoint decays with
    # the time constant droop * volume / speed of sound^2
    droop_coefficient = 5.0e6
    ullage = 4.0e-4
    setpoint_pressure = 7.0e6
    # small enough for constant gas properties
    initial_gap = 100.0
    supply = UnlimitedPressurantSupplyFactory.build()
    feed_system = build_feed_system(
        {"fuel": supply},
        {"fuel": setpoint_pressure},
        ullage=ullage,
        droop_coefficient=droop_coefficient,
    )
    speed_of_sound = CP.PropsSI(
        "A", "T", supply.delivery_temperature, "P", setpoint_pressure, "Nitrogen"
    )
    time_constant = droop_coefficient * ullage / speed_of_sound**2

    errors = []
    for step_count in (20, 40, 80, 160):
        line_states = {
            "fuel": dataclasses.replace(
                feed_system.lines["fuel"].initial_state,
                ullage_pressure=setpoint_pressure - initial_gap,
            )
        }
        for _ in range(step_count):
            line_states = feed_system.get_drained_line_states(
                line_states, {"fuel": 0.0}, time_step=time_constant / step_count
            )
        gap = setpoint_pressure - line_states["fuel"].ullage_pressure
        errors.append(abs(gap / initial_gap - math.exp(-1.0)))

    orders = [
        math.log2(coarse / fine)
        for coarse, fine in zip(errors[:-1], errors[1:], strict=True)
    ]
    # the second-order term is under a tenth of the first at these steps
    assert orders == pytest.approx([1.0] * 3, abs=0.1)


def test_a_droop_through_the_critical_pressure_of_the_gas_is_solved():
    # nitrogen is critical at 33.96 bar, and the enthalpy flash fails just below it
    feed_system = build_feed_system(
        {"fuel": PressurantTankFactory.build()},
        {"fuel": 3.5e6},
        droop_coefficient=1.0e6,
    )

    history = drain(
        feed_system,
        drained_fractions={"fuel": 0.99},
        step_count=400,
        time_step=1.0 / 400,
    )

    pressures = get_pressures(feed_system, history, "fuel")
    assert min(pressures) < 3.3958e6 < max(pressures)

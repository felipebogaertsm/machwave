"""Regulated tanks drained from a bottle, without an engine."""

import math

import CoolProp.CoolProp as CP
import pytest

import machwave.models.feed_systems as feed_systems_models
import machwave.models.propellants as propellants_models
from tests.factories import (
    IdealPressureRegulatorFactory,
    PressurantBottleFactory,
    PropellantLineFactory,
    RegulatedTankFactory,
)

TEMPERATURE = 293.15
# ten times the tolerance of the pressurant root find
PRESSURE_TOLERANCE = 1e-8
ROLES = {
    "oxidizer": propellants_models.ComponentRole.OXIDIZER,
    "fuel": propellants_models.ComponentRole.FUEL,
}


def get_ethanol_density(pressure):
    return CP.PropsSI("D", "T", TEMPERATURE, "P", pressure, "Ethanol")


def build_feed_system(supplies, setpoint_pressures, *, volume=4.0e-3, ullage=4.0e-4):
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
                    regulator=IdealPressureRegulatorFactory.build(
                        setpoint_pressure=setpoint_pressure, supply=supplies[name]
                    ),
                ),
            )
            for name, setpoint_pressure in setpoint_pressures.items()
        ]
    )


def drain(feed_system, *, drained_fractions, step_count):
    """Line states after every step of a drain at a constant rate."""
    line_states = {name: line.initial_state for name, line in feed_system.lines.items()}
    mass_drained = {
        name: drained_fractions[name] * state.fluid_mass / step_count
        for name, state in line_states.items()
    }
    history = [line_states]
    for _ in range(step_count):
        line_states = feed_system.get_drained_line_states(line_states, mass_drained)
        history.append(line_states)
    return history


def get_pressures(feed_system, history, name):
    return [
        feed_system.get_tank_states(line_states)[name].pressure
        for line_states in history
    ]


@pytest.mark.parametrize("pressurant_name", ["Nitrogen", "Helium"])
def test_the_tank_holds_its_setpoint_then_falls_with_the_bottle(pressurant_name):
    setpoint_pressure = 7.0e6
    bottle = PressurantBottleFactory.build(
        pressurant_name=pressurant_name, volume=1.0e-3
    )
    feed_system = build_feed_system({"fuel": bottle}, {"fuel": setpoint_pressure})

    history = drain(feed_system, drained_fractions={"fuel": 0.9}, step_count=50)

    tank_pressures = get_pressures(feed_system, history, "fuel")
    bottle_pressures = [
        bottle.get_state(line_states["fuel"].pressurant_mass).pressure
        for line_states in history
    ]
    assert tank_pressures == pytest.approx(
        [min(setpoint_pressure, pressure) for pressure in bottle_pressures],
        rel=PRESSURE_TOLERANCE,
    )
    assert bottle_pressures[0] > setpoint_pressure > bottle_pressures[-1]
    assert sorted(bottle_pressures, reverse=True) == bottle_pressures


@pytest.mark.parametrize("pressurant_name", ["Nitrogen", "Helium"])
def test_an_expansion_below_the_setpoint_converges_to_one_constant_entropy_expansion(
    pressurant_name,
):
    # with the setpoint just under the bottle pressure and no ullage at the start, all
    # the gas goes from the bottle volume to the bottle and tank volume at one entropy
    bottle = PressurantBottleFactory.build(
        pressurant_name=pressurant_name, initial_pressure=2.0e7, volume=4.0e-3
    )
    setpoint_pressure = bottle.initial_pressure * (1.0 - 1.0e-9)
    volume_drained = 2.0e-3
    feed_system = build_feed_system(
        {"fuel": bottle},
        {"fuel": setpoint_pressure},
        volume=volume_drained,
        ullage=1.0e-12,
    )
    loaded = ("T", bottle.initial_temperature, "P", bottle.initial_pressure)
    expected_pressure = CP.PropsSI(
        "P",
        "D",
        bottle.loaded_mass / (bottle.volume + volume_drained),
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


def test_one_bottle_feeds_two_tanks_at_their_own_setpoints():
    setpoint_pressures = {"oxidizer": 7.0e6, "fuel": 5.0e6}
    bottle = PressurantBottleFactory.build(volume=2.0e-3)
    feed_system = build_feed_system(
        {"oxidizer": bottle, "fuel": bottle}, setpoint_pressures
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

    # the gas both tanks took is the gas the bottle lost
    delivered = sum(state.pressurant_mass for state in history[-1].values())
    assert bottle.get_state(delivered).pressure == pytest.approx(
        pressures["fuel"][-1], rel=PRESSURE_TOLERANCE
    )


def test_a_bottle_per_tank_leaves_the_other_tank_alone():
    setpoint_pressures = {"oxidizer": 7.0e6, "fuel": 7.0e6}
    # equal bottles, but two of them
    supplies = {name: PressurantBottleFactory.build(volume=1.0e-3) for name in ROLES}
    feed_system = build_feed_system(supplies, setpoint_pressures)

    history = drain(
        feed_system, drained_fractions={"oxidizer": 0.9, "fuel": 0.0}, step_count=20
    )

    assert get_pressures(feed_system, history, "oxidizer")[-1] < 7.0e6
    assert get_pressures(feed_system, history, "fuel") == [7.0e6] * 21
    assert history[-1]["fuel"].pressurant_mass == 0.0


@pytest.mark.parametrize(
    ("pressurant_name", "bottle_volume", "drained_fraction", "step_count"),
    # the gas a step would take at the starting bottle pressure is more than the
    # bottle holds, or condenses what is left
    [
        ("Helium", 1.0e-4, 0.9, 5),
        ("Nitrogen", 3.0e-4, 0.9, 5),
        ("Argon", 1.0e-3, 0.648, 36),
    ],
)
def test_a_step_that_nearly_empties_the_bottle_is_solved(
    pressurant_name, bottle_volume, drained_fraction, step_count
):
    bottle = PressurantBottleFactory.build(
        pressurant_name=pressurant_name, volume=bottle_volume
    )
    feed_system = build_feed_system({"fuel": bottle}, {"fuel": 7.0e6})

    history = drain(
        feed_system, drained_fractions={"fuel": drained_fraction}, step_count=step_count
    )

    final_state = history[-1]["fuel"]
    # what is left is a small part of the draw, which scales up the solver tolerance
    assert final_state.ullage_pressure == pytest.approx(
        bottle.get_state(final_state.pressurant_mass).pressure,
        rel=100 * PRESSURE_TOLERANCE,
    )


def test_a_bottle_whose_gas_condenses_stops_the_drain():
    # argon from 300 bar and 250 K is close to its dew line at the setpoint
    bottle = PressurantBottleFactory.build(
        pressurant_name="Argon", volume=2.0e-4, initial_temperature=250.0
    )
    feed_system = build_feed_system({"fuel": bottle}, {"fuel": 7.0e6})

    with pytest.raises(ValueError, match="condenses"):
        drain(feed_system, drained_fractions={"fuel": 0.9}, step_count=50)


# a tank full to the brim has no ullage gas to hold the pressure
@pytest.mark.parametrize("ullage", [4.0e-4, 0.0])
def test_no_gas_flows_back_from_a_tank_that_stops_draining(ullage):
    bottle = PressurantBottleFactory.build(volume=1.0e-3)
    feed_system = build_feed_system(
        {"oxidizer": bottle, "fuel": bottle},
        {"oxidizer": 7.0e6, "fuel": 7.0e6},
        ullage=ullage,
    )

    history = drain(
        feed_system, drained_fractions={"oxidizer": 0.9, "fuel": 0.0}, step_count=20
    )

    # the bottle falls past the tank that keeps its liquid
    assert get_pressures(feed_system, history, "oxidizer")[-1] < 6.0e6
    assert get_pressures(feed_system, history, "fuel") == [7.0e6] * 21


def test_a_tank_that_falls_to_its_saturation_pressure_stops_the_drain():
    # nitrous oxide saturates at 50.6 bar at 293.15 K
    line = PropellantLineFactory.build(
        tank=RegulatedTankFactory.build(
            volume=4.0e-3,
            temperature=TEMPERATURE,
            initial_fluid_mass=2.5,
            regulator=IdealPressureRegulatorFactory.build(
                supply=PressurantBottleFactory.build(volume=5.0e-4)
            ),
        )
    )
    feed_system = feed_systems_models.PressureFedFeedSystem([line])
    history = drain(feed_system, drained_fractions={"oxidizer": 0.95}, step_count=50)

    with pytest.raises(ValueError, match="saturation pressure of N2O"):
        get_pressures(feed_system, history, "oxidizer")


def test_the_regulator_rejects_a_bottle_at_its_setpoint():
    with pytest.raises(ValueError, match="must be below the initial pressure"):
        IdealPressureRegulatorFactory.build(
            supply=PressurantBottleFactory.build(initial_pressure=7.0e6)
        )

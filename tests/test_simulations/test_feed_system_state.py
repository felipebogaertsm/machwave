"""A single oxidizer line drained at a fixed chamber pressure, with no engine."""

import CoolProp.CoolProp as CP
import numpy as np
import pytest

import machwave.simulation.feed_system_state as feed_system_states
import tests.factories as factories

CHAMBER_PRESSURE = 30e5
TANK_TEMPERATURE = 300.0
TANK_VOLUME = 3.0e-4
OXIDIZER_MASS = 0.15
TIME_STEP = 5e-3


def build_state(*, isothermal=True, tank=None, **line_overrides):
    tank = tank or factories.TankFactory.build(
        volume=TANK_VOLUME,
        temperature=TANK_TEMPERATURE,
        initial_fluid_mass=OXIDIZER_MASS,
        isothermal=isothermal,
    )
    return feed_system_states.FeedSystemState(
        feed_system=factories.SingleLinePressureFedFeedSystemFactory.build(
            line=factories.PropellantLineFactory.build(tank=tank, **line_overrides)
        ),
        injector=factories.InjectorFactory.build(
            elements={
                # incompressible limit, which costs no equilibrium flow
                "oxidizer": factories.InjectorElementFactory.build(
                    area=1.4e-5 / 0.48, non_equilibrium_factor=np.inf
                )
            }
        ),
    )


def evaluate(state, *, time=0.0, chamber_pressure=CHAMBER_PRESSURE, burnt_out=False):
    return state.evaluate(
        time=time,
        chamber_pressure=chamber_pressure,
        time_step=TIME_STEP,
        has_burnt_out=burnt_out,
    )


def drain(state):
    """Every step until the feed ends."""
    steps = []
    while not steps or not steps[-1].is_last_feeding_step:
        steps.append(evaluate(state, time=len(steps) * TIME_STEP))
        state.advance(steps[-1], time_step=TIME_STEP)
    return steps


@pytest.fixture(scope="module", params=[True, False], ids=["isothermal", "adiabatic"])
def drained(request):
    state = build_state(isothermal=request.param)
    return state, drain(state)


def test_the_mass_drained_equals_the_integral_of_the_line_flow(drained):
    state, steps = drained
    fluid_mass = state.fluid_mass_per_line["oxidizer"]
    delivered = TIME_STEP * sum(state.mass_flow_rate_per_line["oxidizer"])

    assert len(fluid_mass) == len(steps) + 1
    assert OXIDIZER_MASS - fluid_mass[-1] == pytest.approx(delivered, rel=1e-12)
    # the last step stops at the chamber pressure, so it drains nothing
    assert np.all(np.diff(fluid_mass) <= 0.0)


def test_an_isothermal_tank_holds_the_saturation_pressure():
    state = build_state()
    steps = [evaluate(state)]
    state.advance(steps[0], time_step=TIME_STEP)
    evaluate(state, time=TIME_STEP)

    assert state.internal_energy_per_line == {"oxidizer": None}
    assert state.tank_pressure_per_line["oxidizer"] == pytest.approx(
        [CP.PropsSI("P", "T", TANK_TEMPERATURE, "Q", 0, "N2O")] * 2
    )


def test_a_tank_with_an_energy_balance_cools_and_loses_pressure():
    state = build_state(isothermal=False)
    drain(state)

    assert state.tank_temperature_per_line["oxidizer"][-1] < TANK_TEMPERATURE
    assert np.all(np.diff(state.tank_pressure_per_line["oxidizer"]) < 0.0)


def test_the_line_switches_to_vapor_once_the_liquid_runs_out():
    state = build_state()
    steps = drain(state)
    liquid_masses = [step.tank_states["oxidizer"].liquid_mass for step in steps]
    flows = state.mass_flow_rate_per_line["oxidizer"]
    vapor_index = next(
        index
        for index, liquid_mass in enumerate(liquid_masses)
        if liquid_mass < flows[0] * TIME_STEP
    )
    liquid_density, vapor_density = (
        CP.PropsSI("D", "T", TANK_TEMPERATURE, "Q", quality, "N2O")
        for quality in (0, 1)
    )

    # incompressible orifice flow scales with the square root of the density
    assert 0 < vapor_index < len(steps)
    assert flows[vapor_index] / flows[0] == pytest.approx(
        np.sqrt(vapor_density / liquid_density), rel=1e-6
    )


@pytest.mark.parametrize(
    "conditions",
    [
        dict(burnt_out=True),
        dict(chamber_pressure=80e5),  # above the 59 bar in the tank
    ],
    ids=["burnt out", "chamber above tank pressure"],
)
def test_nothing_flows_once_the_feed_stops(conditions):
    state = build_state()
    step = evaluate(state, **conditions)
    state.advance(step, time_step=TIME_STEP)

    assert step.is_last_feeding_step
    assert step.mass_flows == {"oxidizer": 0.0}
    assert state.fluid_mass_per_line["oxidizer"] == [OXIDIZER_MASS] * 2


def test_a_regulated_tank_records_its_pressurant_tank():
    state = build_state(
        tank=factories.RegulatedTankFactory.build(
            volume=TANK_VOLUME,
            temperature=280.0,
            initial_fluid_mass=OXIDIZER_MASS,
            regulator=factories.PressureRegulatorFactory.build(
                supply=factories.PressurantTankFactory.build(volume=1.0e-4)
            ),
        )
    )
    state.advance(evaluate(state), time_step=TIME_STEP)
    evaluate(state, time=TIME_STEP)

    pressurant_pressure = state.pressurant_tank_pressure_per_line["oxidizer"]
    assert pressurant_pressure[1] < pressurant_pressure[0] == pytest.approx(3.0e7)
    assert state.pressurant_mass_per_line["oxidizer"][-1] > 0.0
    assert np.isnan(state.regulation_end_time_per_line["oxidizer"])


def test_a_placed_tank_gives_the_center_of_gravity_of_the_oxidizer():
    placement = factories.TankPlacementFactory.build()
    step = evaluate(build_state(tank_placement=placement))

    assert step.propellant_mass == pytest.approx(OXIDIZER_MASS)
    assert step.center_of_gravity[0] > placement.nozzle_exit_to_aft_end_distance

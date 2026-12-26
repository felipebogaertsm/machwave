"""
Ethanol heated in a regenerative jacket between the line loss and the injector.

The stated properties come from the ethanol equation of state of Schroeder et al.
(2014), J. Phys. Chem. Ref. Data 43, 043102, rounded to four digits, so they are
compared within 0.1 %.
"""

import math

import CoolProp.CoolProp as CP
import pytest

import machwave.models.feed_systems as feed_systems_models
import machwave.models.propellants.components as propellant_components
from tests.factories import (
    FluidStateFactory,
    InjectorElementFactory,
    InjectorFactory,
    PropellantLineFactory,
    RegenerativeJacketSpecFactory,
    SingleLinePressureFedFeedSystemFactory,
)

LINE_LOSS = 2e5
MASS_FLOW = 0.5
CHAMBER_PRESSURE = 30e5
# 42 bar at the jacket inlet and 36 bar at its outlet
HEAD_STATE = FluidStateFactory.build(
    fluid_name="Ethanol",
    pressure=42e5 + LINE_LOSS,
    temperature=298.15,
    density=CP.PropsSI("D", "T", 298.15, "P", 42e5 + LINE_LOSS, "Ethanol"),
)


def build_line(**overrides):
    kwargs = dict(
        name="fuel",
        role=propellant_components.ComponentRole.FUEL,
        resistance=feed_systems_models.FixedPressureDrop(pressure_drop=LINE_LOSS),
        jacket=RegenerativeJacketSpecFactory.build(),
    )
    kwargs.update(overrides)
    return PropellantLineFactory.build(**kwargs)


def solve(line, element):
    feed_system = SingleLinePressureFedFeedSystemFactory.build(line=line)
    return feed_system.get_line_mass_flows(
        CHAMBER_PRESSURE,
        injector=InjectorFactory.build(elements={line.name: element}),
        head_states={line.name: HEAD_STATE},
    )[line.name]


def test_the_injector_inlet_is_the_jacket_outlet():
    inlet = build_line().get_injector_inlet_state(HEAD_STATE, line_loss=LINE_LOSS)

    assert inlet.pressure == pytest.approx(36e5)
    assert inlet.temperature == pytest.approx(448.15)
    assert inlet.density == pytest.approx(614.3, rel=1e-3)


def test_the_heat_pickup_is_the_flow_times_the_enthalpy_rise():
    heat_pickup = build_line().get_jacket_heat_pickup(HEAD_STATE, mass_flow=MASS_FLOW)

    assert heat_pickup / MASS_FLOW == pytest.approx(478.4e3, rel=1e-3)


def test_a_line_without_flow_picks_up_no_heat():
    assert build_line().get_jacket_heat_pickup(HEAD_STATE, mass_flow=0.0) == 0.0


def test_the_element_passes_the_heated_propellant():
    element = InjectorElementFactory.build(discharge_coefficient=0.6, area=1.5e-5)

    # the chamber is above the 21 bar vapor pressure, so the orifice is incompressible
    assert solve(build_line(), element) == pytest.approx(
        0.6 * 1.5e-5 * math.sqrt(2.0 * 614.3 * (36e5 - CHAMBER_PRESSURE)), rel=1e-3
    )


# at 474 K the coolant would boil at the line loss of the first trial flow
@pytest.mark.parametrize("outlet_temperature", [448.15, 474.0])
def test_a_quadratic_line_loss_is_solved_with_the_cold_density(outlet_temperature):
    element = InjectorElementFactory.build(
        discharge_coefficient=0.6, area=1.5e-5, non_equilibrium_factor=math.inf
    )
    line = build_line(
        jacket=RegenerativeJacketSpecFactory.build(
            coolant_temperature_rise=outlet_temperature - HEAD_STATE.temperature
        ),
        resistance=feed_systems_models.QuadraticLoss(
            loss_coefficient=50.0, flow_area=3.0e-5
        ),
    )
    flow = solve(line, element)
    line_loss = 50.0 * flow**2 / (2.0 * HEAD_STATE.density * 3.0e-5**2)
    inlet_pressure = HEAD_STATE.pressure - line_loss - line.jacket.pressure_drop
    inlet_density = CP.PropsSI(
        "D", "T", outlet_temperature, "P", inlet_pressure, "Ethanol"
    )

    # tolerance of the line flow root find
    assert flow == pytest.approx(
        0.6 * 1.5e-5 * math.sqrt(2.0 * inlet_density * (inlet_pressure - 30e5)),
        rel=1e-6,
    )


def test_the_jacket_counts_against_the_zero_flow_inlet_pressure():
    feed_system = SingleLinePressureFedFeedSystemFactory.build(line=build_line())

    assert feed_system.get_zero_flow_inlet_pressures({"fuel": HEAD_STATE})[
        "fuel"
    ] == pytest.approx(36e5)


def test_a_coolant_that_boils_names_the_line_and_both_temperatures():
    # ethanol saturates at 483.10 K at 36 bar
    line = build_line(
        jacket=RegenerativeJacketSpecFactory.build(coolant_temperature_rise=190.0)
    )

    with pytest.raises(ValueError, match=r"'fuel'.*488\.15 K.*483\.10 K"):
        line.get_jacket_heat_pickup(HEAD_STATE, mass_flow=MASS_FLOW)


def test_a_cooler_outlet_just_below_the_critical_pressure_does_not_boil():
    outlet_pressure = 0.9999 * CP.PropsSI("Pcrit", "Ethanol")
    head_state = FluidStateFactory.build(
        fluid_name="Ethanol",
        pressure=outlet_pressure + 6e5 + LINE_LOSS,
        temperature=298.15,
        density=HEAD_STATE.density,
    )

    assert build_line().get_jacket_heat_pickup(head_state, mass_flow=MASS_FLOW) > 0.0


def test_an_outlet_past_the_critical_temperature_boils_below_the_critical_pressure():
    line = build_line(
        jacket=RegenerativeJacketSpecFactory.build(coolant_temperature_rise=250.0)
    )

    with pytest.raises(ValueError, match=r"'fuel'.*548\.15 K.*483\.10 K"):
        line.get_jacket_heat_pickup(HEAD_STATE, mass_flow=MASS_FLOW)


def test_a_supercritical_outlet_pressure_does_not_boil():
    # 70 bar outlet, above the 62.7 bar and 514.7 K critical point
    line = build_line(
        jacket=RegenerativeJacketSpecFactory.build(coolant_temperature_rise=250.0)
    )
    head_state = FluidStateFactory.build(
        fluid_name="Ethanol",
        pressure=70e5 + 6e5 + LINE_LOSS,
        temperature=298.15,
        density=HEAD_STATE.density,
    )

    enthalpy_rise = CP.PropsSI("H", "T", 548.15, "P", 70e5, "Ethanol") - CP.PropsSI(
        "H", "T", 298.15, "P", 76e5, "Ethanol"
    )
    assert line.get_jacket_heat_pickup(
        head_state, mass_flow=MASS_FLOW
    ) == pytest.approx(MASS_FLOW * enthalpy_rise)
    assert line.get_injector_inlet_state(
        head_state, line_loss=LINE_LOSS
    ).density == pytest.approx(CP.PropsSI("D", "T", 548.15, "P", 70e5, "Ethanol"))


def test_lines_of_one_role_share_their_heat_over_the_molar_flow():
    feed_system = feed_systems_models.PressureFedFeedSystem(
        [
            build_line(name="jacketed", tank=None),
            build_line(name="film", jacket=None, tank=None),
        ]
    )
    molar_mass = CP.PropsSI("M", "N2O")

    gains = feed_system.get_molar_enthalpy_gains(
        {"jacketed": 0.3, "film": 0.1}, heat_pickups={"jacketed": 2.0e5}
    )

    assert gains == {
        propellant_components.ComponentRole.FUEL: pytest.approx(
            2.0e5 / 0.4 * molar_mass
        )
    }

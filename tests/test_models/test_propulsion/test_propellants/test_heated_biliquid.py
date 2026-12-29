"""Flame temperature of a biliquid propellant heated before injection."""

import dataclasses

import pytest

import machwave.models.propellants.components as propellant_components
from tests.factories import (
    BiliquidPropellantFactory,
    FuelComponentFactory,
    LiquidOxygenComponentFactory,
)

FUEL = propellant_components.ComponentRole.FUEL
# ethanol from 298.15 K at 42 bar to 448.15 K at 36 bar
ENTHALPY_GAIN = 478.4e3  # [J/kg]


@pytest.fixture(scope="module")
def propellant():
    return BiliquidPropellantFactory.build(
        components=[
            LiquidOxygenComponentFactory.build(initial_temperature=90.17),
            FuelComponentFactory.build(),
        ],
        oxidizer_to_fuel_ratio=1.4,
    )


def get_flame_temperature(propellant):
    return propellant.evaluate(
        chamber_pressure=30e5, mixture_ratio=1.4
    ).adiabatic_flame_temperature


def test_heated_ethanol_burns_hotter(propellant):
    heated = propellant.get_heated_propellant({FUEL: ENTHALPY_GAIN})

    # reference values rounded to 1 K, quantized enthalpy gain worth only 0.02 K
    assert get_flame_temperature(propellant) == pytest.approx(3136.0, abs=0.6)
    assert get_flame_temperature(heated) == pytest.approx(3182.0, abs=0.6)


def test_heated_flame_temperature_does_not_depend_on_how_the_formula_is_written(
    propellant,
):
    oxidizer, ethanol = propellant.components
    doubled_formula = dataclasses.replace(
        ethanol,
        chemical_formula={"C": 4, "H": 12, "O": 2},
        enthalpy=2 * ethanol.enthalpy,
    )
    rewritten = BiliquidPropellantFactory.build(
        components=[oxidizer, doubled_formula], oxidizer_to_fuel_ratio=1.4
    )

    # the reactant card rounds the enthalpy to 0.1 cal/mol, far below 0.01 K
    assert get_flame_temperature(
        rewritten.get_heated_propellant({FUEL: ENTHALPY_GAIN})
    ) == pytest.approx(
        get_flame_temperature(propellant.get_heated_propellant({FUEL: ENTHALPY_GAIN})),
        abs=0.01,
    )


def test_no_gain_is_the_propellant_itself(propellant):
    assert propellant.get_heated_propellant({}) is propellant
    assert propellant.get_heated_propellant({FUEL: 0.0}) is propellant
    # an additive line can cool the chamber, but the equilibrium leaves it out
    additive = propellant_components.ComponentRole.ADDITIVE
    assert propellant.get_heated_propellant({additive: ENTHALPY_GAIN}) is propellant


def test_gains_within_the_quantization_share_one_propellant(propellant):
    heated = propellant.get_heated_propellant({FUEL: 400000.0})

    assert propellant.get_heated_propellant({FUEL: 400020.0}) is heated
    assert propellant.get_heated_propellant({FUEL: 402000.0}) is not heated

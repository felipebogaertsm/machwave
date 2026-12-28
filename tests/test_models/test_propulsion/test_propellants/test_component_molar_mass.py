"""Molar mass of a propellant component from its chemical formula."""

import CoolProp.CoolProp as CP
import pytest

from tests.factories import FuelComponentFactory


@pytest.mark.parametrize(
    ("chemical_formula", "fluid_name"),
    [
        ({"C": 2, "H": 6, "O": 1}, "Ethanol"),
        ({"C": 12, "H": 26}, "n-Dodecane"),
        ({"N": 2, "O": 1}, "NitrousOxide"),
        ({"S": 1, "F": 6}, "SulfurHexafluoride"),
        ({"H": 1, "CL": 1}, "HydrogenChloride"),
    ],
)
def test_molar_mass_matches_the_equation_of_state(chemical_formula, fluid_name):
    component = FuelComponentFactory.build(chemical_formula=chemical_formula)

    # older equations of state use earlier atomic weights, within 0.01 %
    assert component.molar_mass == pytest.approx(CP.PropsSI("M", fluid_name), rel=1e-4)


def test_an_element_without_an_atomic_weight_is_refused():
    component = FuelComponentFactory.build(name="Fuel", chemical_formula={"Xx": 1})

    with pytest.raises(ValueError, match="'Xx' of component 'Fuel'"):
        component.molar_mass

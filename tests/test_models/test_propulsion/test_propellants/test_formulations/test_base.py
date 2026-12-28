"""Tests for the propellant JSON loader."""

import json

import pytest

import machwave.models.propellants.categories as propellant_categories
import machwave.models.propellants.categories.base as propellant_base
import machwave.models.propellants.components as propellant_components
import machwave.models.propellants.formulations.base as formulations_base

OXIDIZER = {
    "name": "KNO3",
    "mass_fraction": 0.65,
    "role": "oxidizer",
    "density": 2109.0,
    "chemical_formula": {"K": 1, "N": 1, "O": 3},
    "enthalpy": -494600.0,
}
FUEL = {
    "name": "Sucrose",
    "mass_fraction": 0.35,
    "role": "fuel",
    "density": 1587.0,
    "chemical_formula": {"C": 12, "H": 22, "O": 11},
    "enthalpy": -2226100.0,
}
BURN_RATE_MAP = [{"min": 0, "max": 1e7, "a": 5.0, "n": 0.5}]


def _write_json(directory, data):
    filepath = directory / "propellant.json"
    filepath.write_text(json.dumps(data))
    return filepath


def _without_mass_fraction(component):
    return {key: component[key] for key in component if key != "mass_fraction"}


class TestParseMixtureType:
    """Tests for _parse_mixture_type function."""

    def test_parse_solid_mixture_type(self):
        data = {"mixture_type": "solid"}
        result = formulations_base._parse_mixture_type(data)
        assert result == propellant_categories.MixtureType.SOLID

    def test_parse_biliquid_mixture_type(self):
        data = {"mixture_type": "biliquid"}
        result = formulations_base._parse_mixture_type(data)
        assert result == propellant_categories.MixtureType.BILIQUID

    def test_parse_uppercase_mixture_type(self):
        data = {"mixture_type": "SOLID"}
        result = formulations_base._parse_mixture_type(data)
        assert result == propellant_categories.MixtureType.SOLID

    def test_missing_mixture_type_raises_error(self):
        data = {}
        with pytest.raises(ValueError, match="must contain 'mixture_type'"):
            formulations_base._parse_mixture_type(data)

    def test_invalid_mixture_type_raises_error(self):
        data = {"mixture_type": "invalid"}
        with pytest.raises(ValueError, match="Invalid mixture_type"):
            formulations_base._parse_mixture_type(data)


class TestParseComponent:
    """Tests for _parse_component function."""

    def test_parse_oxidizer_component(self):
        comp_data = {
            "name": "KNO3",
            "mass_fraction": 0.65,
            "role": "oxidizer",
            "density": 2109.0,
            "chemical_formula": {"K": 1, "N": 1, "O": 3},
            "enthalpy": -494600.0,
            "temperature": 298.15,
        }
        result = formulations_base._parse_component(comp_data)

        assert result.name == "KNO3"
        assert result.role == propellant_components.ComponentRole.OXIDIZER
        assert result.density == 2109.0
        assert result.chemical_formula == {"K": 1, "N": 1, "O": 3}
        assert result.enthalpy == -494600.0
        assert result.initial_temperature == 298.15

    def test_parse_fuel_component(self):
        comp_data = {
            "name": "RP1",
            "mass_fraction": 0.35,
            "role": "fuel",
            "density": 820.0,
            "chemical_formula": {"C": 1, "H": 1.95},
            "enthalpy": -23500.0,
        }
        result = formulations_base._parse_component(comp_data)

        assert result.name == "RP1"
        assert result.role == propellant_components.ComponentRole.FUEL
        assert result.density == 820.0

    def test_parse_additive_component(self):
        comp_data = {
            "name": "Aluminum",
            "mass_fraction": 0.14,
            "role": "additive",
            "density": 2700.0,
            "chemical_formula": {"Al": 1},
            "enthalpy": 0.0,
        }
        result = formulations_base._parse_component(comp_data)
        assert result.role == propellant_components.ComponentRole.ADDITIVE

    def test_parse_component_with_default_temperature(self):
        comp_data = {
            "name": "Test",
            "mass_fraction": 1.0,
            "role": "fuel",
            "density": 1000.0,
            "chemical_formula": {"H": 2},
            "enthalpy": 0.0,
        }
        result = formulations_base._parse_component(comp_data)

        assert result.initial_temperature == 298.15

    def test_missing_density_raises_error(self):
        comp_data = {
            "name": "KNO3",
            "mass_fraction": 1.0,
            "role": "oxidizer",
            # Missing density
            "chemical_formula": {"K": 1, "N": 1, "O": 3},
            "enthalpy": -494600.0,
        }
        with pytest.raises(KeyError):
            formulations_base._parse_component(comp_data)

    def test_invalid_role_raises_error(self):
        comp_data = {
            "name": "Test",
            "mass_fraction": 1.0,
            "role": "invalid",
            "density": 1000.0,
        }
        with pytest.raises(ValueError, match="Invalid component role"):
            formulations_base._parse_component(comp_data)

    def test_missing_required_field_raises_error(self):
        comp_data = {
            "name": "Test",
            "role": "fuel",
            "density": 1000.0,
            "enthalpy": 0.0,
            # Missing mass_fraction and chemical_formula
        }
        with pytest.raises(KeyError):
            formulations_base._parse_component(comp_data)


class TestParseProperties:
    """Tests for _parse_properties function."""

    def test_parse_properties_when_present(self):
        data = {
            "properties": {
                "k_chamber": 1.24,
                "k_exhaust": 1.23,
                "adiabatic_flame_temperature": 3580.0,
                "molecular_weight_chamber": 0.0225,
                "molecular_weight_exhaust": 0.0230,
                "i_sp_frozen": 325.0,
                "i_sp_shifting": 345.0,
                "qsi_chamber": 0.0,
                "qsi_exhaust": 0.0,
            }
        }
        result = formulations_base._parse_properties(data)

        assert result is not None
        assert result.k_chamber == 1.24
        assert result.k_exhaust == 1.23
        assert result.adiabatic_flame_temperature == 3580.0
        assert result.i_sp_frozen == 325.0
        assert result.qsi_chamber == 0.0

    def test_parse_properties_when_absent(self):
        data = {}
        result = formulations_base._parse_properties(data)
        assert result is None

    def test_missing_required_property_raises_error(self):
        data = {
            "properties": {
                "k_chamber": 1.24,
                # Missing other required fields
            }
        }
        with pytest.raises(KeyError):
            formulations_base._parse_properties(data)


class TestGetPropellantFromJSON:
    @pytest.mark.parametrize("burn_rate_field", ["burn_rate_map", "burn_rate"])
    def test_solid(self, tmp_path, burn_rate_field):
        filepath = _write_json(
            tmp_path,
            {
                "mixture_type": "solid",
                "name": "Test Solid",
                "components": [OXIDIZER, FUEL],
                burn_rate_field: BURN_RATE_MAP,
            },
        )
        propellant = formulations_base.get_propellant_from_json(filepath)

        assert isinstance(propellant, propellant_categories.SolidPropellant)
        assert propellant.name == "Test Solid"
        assert [component.name for component in propellant.components] == [
            "KNO3",
            "Sucrose",
        ]
        assert propellant.mass_fractions == (0.65, 0.35)
        assert propellant.properties is None
        assert propellant.burn_rate_map == BURN_RATE_MAP

    def test_biliquid(self, tmp_path):
        filepath = _write_json(
            tmp_path,
            {
                "mixture_type": "biliquid",
                "name": "Test Biliquid",
                "components": [
                    _without_mass_fraction(OXIDIZER),
                    _without_mass_fraction(FUEL),
                ],
                "oxidizer_to_fuel_ratio": 2.5,
            },
        )
        propellant = formulations_base.get_propellant_from_json(filepath)

        assert isinstance(propellant, propellant_categories.BiliquidPropellant)
        assert propellant.name == "Test Biliquid"
        assert [component.name for component in propellant.components] == [
            "KNO3",
            "Sucrose",
        ]
        assert propellant.oxidizer_to_fuel_ratio == 2.5

    def test_hybrid(self, tmp_path):
        filepath = _write_json(
            tmp_path,
            {
                "mixture_type": "hybrid",
                "name": "Test Hybrid",
                "fluid_component": OXIDIZER,
                "solid_components": [{**FUEL, "mass_fraction": 1.0}],
                "regression_rate_coefficient": 1e-4,
                "regression_rate_exponent": 0.5,
                "min_fluid_mass_flux": 10.0,
                "max_fluid_mass_flux": 400.0,
            },
        )
        propellant = formulations_base.get_propellant_from_json(filepath)

        assert isinstance(propellant, propellant_categories.HybridPropellant)
        assert propellant.name == "Test Hybrid"
        assert propellant.fluid_component.name == "KNO3"
        assert [
            component.name for component in propellant.solid_mixture.components
        ] == ["Sucrose"]
        assert list(propellant.solid_mixture.mass_fractions) == [1.0]
        assert propellant.regression_rate_coefficient == 1e-4
        assert propellant.regression_rate_exponent == 0.5
        assert propellant.min_fluid_mass_flux == 10.0
        assert propellant.max_fluid_mass_flux == 400.0

    @pytest.mark.parametrize("mixture_type", ["solid", "biliquid"])
    def test_missing_components_raises_error(self, tmp_path, mixture_type):
        filepath = _write_json(tmp_path, {"mixture_type": mixture_type, "name": "Test"})
        with pytest.raises(propellant_base.PropellantValidationError, match="requires"):
            formulations_base.get_propellant_from_json(filepath)

    def test_solid_without_mass_fraction_raises_error(self, tmp_path):
        filepath = _write_json(
            tmp_path,
            {
                "mixture_type": "solid",
                "name": "Test",
                "components": [OXIDIZER, _without_mass_fraction(FUEL)],
            },
        )
        with pytest.raises(KeyError, match="mass_fraction"):
            formulations_base.get_propellant_from_json(filepath)

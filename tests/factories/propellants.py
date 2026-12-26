"""
ThermochemicalProperties uses polyfactory's DataclassFactory (the model is a
frozen, kw_only dataclass with strict validation bounds); the rest are plain
builders so chemical formulas stay deterministic rather than randomized.
"""

from __future__ import annotations

from typing import Any

from polyfactory.factories import DataclassFactory

import machwave.core.conversions as conversions
import machwave.models.propellants.categories as categories
import machwave.models.propellants.components as components
import machwave.models.propellants.properties as properties

# CEA thermo library value for gaseous nitrous oxide
CEA_NITROUS_OXIDE_GAS_HEAT_OF_FORMATION = 81600.0  # [J/mol]
# RocketCEA's built-in "Ethanol" card, liquid at 298.15 K
ROCKETCEA_ETHANOL_ENTHALPY = -66370.0  # [cal/mol]
# RocketCEA's built-in "LOX" card, liquid at the normal boiling point
ROCKETCEA_LIQUID_OXYGEN_ENTHALPY = -3102.0  # [cal/mol]
ROCKETCEA_LIQUID_OXYGEN_TEMPERATURE = 90.18  # [K]


class SolidPropellantPropertiesFactory(
    DataclassFactory[properties.ThermochemicalProperties]
):
    __model__ = properties.ThermochemicalProperties

    @classmethod
    def k_chamber(cls) -> float:
        return 1.15

    @classmethod
    def k_exhaust(cls) -> float:
        return 1.10

    @classmethod
    def adiabatic_flame_temperature(cls) -> float:
        return 3200.0

    @classmethod
    def molecular_weight_chamber(cls) -> float:
        return 0.04

    @classmethod
    def molecular_weight_exhaust(cls) -> float:
        return 0.041

    @classmethod
    def i_sp_frozen(cls) -> float:
        return 250.0

    @classmethod
    def i_sp_shifting(cls) -> float:
        return 255.0

    @classmethod
    def qsi_chamber(cls) -> float:
        return 0.3

    @classmethod
    def qsi_exhaust(cls) -> float:
        return 0.32


class BiliquidPropellantPropertiesFactory(
    DataclassFactory[properties.ThermochemicalProperties]
):
    """qsi values are zero — biliquid combustion has no condensed phase."""

    __model__ = properties.ThermochemicalProperties

    @classmethod
    def k_chamber(cls) -> float:
        return 1.20

    @classmethod
    def k_exhaust(cls) -> float:
        return 1.15

    @classmethod
    def adiabatic_flame_temperature(cls) -> float:
        return 3600.0

    @classmethod
    def molecular_weight_chamber(cls) -> float:
        return 0.02

    @classmethod
    def molecular_weight_exhaust(cls) -> float:
        return 0.021

    @classmethod
    def i_sp_frozen(cls) -> float:
        return 300.0

    @classmethod
    def i_sp_shifting(cls) -> float:
        return 310.0

    @classmethod
    def qsi_chamber(cls) -> float:
        return 0.0

    @classmethod
    def qsi_exhaust(cls) -> float:
        return 0.0


class OxidizerComponentFactory:
    """Defaults to saturated liquid nitrous oxide at 298.15 K."""

    @classmethod
    def build(cls, **overrides: Any) -> components.PropellantComponent:
        kwargs: dict[str, Any] = dict(
            name="N2O(L)",
            role=components.ComponentRole.OXIDIZER,
            chemical_formula={"N": 2, "O": 1},
            fluid_name="NitrousOxide",
            gas_heat_of_formation=CEA_NITROUS_OXIDE_GAS_HEAT_OF_FORMATION,
            initial_temperature=components.CEA_REFERENCE_TEMPERATURE,
        )
        kwargs.update(overrides)
        return components.PropellantComponent.from_saturated_liquid(**kwargs)


class LiquidOxygenComponentFactory:
    """Defaults to liquid oxygen at its normal boiling point."""

    @classmethod
    def build(cls, **overrides: Any) -> components.PropellantComponent:
        kwargs: dict[str, Any] = dict(
            name="LOX",
            role=components.ComponentRole.OXIDIZER,
            density=1141.0,
            chemical_formula={"O": 2},
            enthalpy=conversions.convert_cal_per_mol_to_joules_per_mol(
                ROCKETCEA_LIQUID_OXYGEN_ENTHALPY
            ),
            initial_temperature=ROCKETCEA_LIQUID_OXYGEN_TEMPERATURE,
        )
        kwargs.update(overrides)
        return components.PropellantComponent(**kwargs)


class FuelComponentFactory:
    """Defaults to liquid ethanol at 298.15 K."""

    @classmethod
    def build(cls, **overrides: Any) -> components.PropellantComponent:
        kwargs: dict[str, Any] = dict(
            name="Ethanol",
            role=components.ComponentRole.FUEL,
            density=789.0,
            chemical_formula={"C": 2, "H": 6, "O": 1},
            enthalpy=conversions.convert_cal_per_mol_to_joules_per_mol(
                ROCKETCEA_ETHANOL_ENTHALPY
            ),
            initial_temperature=components.CEA_REFERENCE_TEMPERATURE,
        )
        kwargs.update(overrides)
        return components.PropellantComponent(**kwargs)


class HydroxylTerminatedPolybutadieneComponentFactory:
    """Defaults to the bundled MIT Cherry Limeade binder at 298.15 K."""

    @classmethod
    def build(cls, **overrides: Any) -> components.PropellantComponent:
        kwargs: dict[str, Any] = dict(
            name="HTPB",
            role=components.ComponentRole.FUEL,
            density=920.0,
            chemical_formula={"C": 8, "H": 14},
            enthalpy=-83700.0,
            initial_temperature=components.CEA_REFERENCE_TEMPERATURE,
        )
        kwargs.update(overrides)
        return components.PropellantComponent(**kwargs)


class AmmoniumPerchlorateComponentFactory:
    """Defaults to the bundled MIT Cherry Limeade oxidizer at 298.15 K."""

    @classmethod
    def build(cls, **overrides: Any) -> components.PropellantComponent:
        kwargs: dict[str, Any] = dict(
            name="AP",
            role=components.ComponentRole.OXIDIZER,
            density=1950.0,
            chemical_formula={"H": 4, "Cl": 1, "N": 1, "O": 4},
            enthalpy=-296200.0,
            initial_temperature=components.CEA_REFERENCE_TEMPERATURE,
        )
        kwargs.update(overrides)
        return components.PropellantComponent(**kwargs)


class HybridPropellantFactory:
    """
    Defaults to liquid nitrous oxide with a solid hydroxyl-terminated polybutadiene.

    The regression rate is the fit of the same fuel with oxygen in Zilliac, G., &
    Karabeyoglu, M. A. (2006), AIAA 2006-4504, Table 2, No. 2.
    """

    @classmethod
    def build(cls, **overrides: Any) -> categories.HybridPropellant:
        fluid_component = (
            overrides.pop("fluid_component", None) or OxidizerComponentFactory.build()
        )
        solid_components = overrides.pop("solid_components", None)
        if solid_components is None:
            solid_components = [HydroxylTerminatedPolybutadieneComponentFactory.build()]
        cgs_unit_mass_flux = conversions.convert_mass_flux_cgs_to_metric(1.0)
        kwargs: dict[str, Any] = dict(
            name="N2O/HTPB",
            fluid_component=fluid_component,
            solid_components=solid_components,
            solid_mass_fractions=[1.0],
            regression_rate_coefficient=(
                conversions.convert_millimeter_per_second_to_meter_per_second(0.146)
                / cgs_unit_mass_flux**0.681
            ),
            regression_rate_exponent=0.681,
            min_fluid_mass_flux=conversions.convert_mass_flux_cgs_to_metric(3.8),
            max_fluid_mass_flux=conversions.convert_mass_flux_cgs_to_metric(30.2),
        )
        kwargs.update(overrides)
        return categories.HybridPropellant(**kwargs)


class BiliquidPropellantFactory:
    @classmethod
    def build(cls, **overrides: Any) -> categories.BiliquidPropellant:
        component_list = overrides.pop("components", None)
        if component_list is None:
            component_list = [
                OxidizerComponentFactory.build(),
                FuelComponentFactory.build(),
            ]
        kwargs: dict[str, Any] = dict(
            name="N2O/Ethanol",
            components=component_list,
            oxidizer_to_fuel_ratio=2.0,
        )
        kwargs.update(overrides)
        return categories.BiliquidPropellant(**kwargs)

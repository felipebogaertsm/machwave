"""
ThermochemicalProperties uses polyfactory's DataclassFactory (the model is a
frozen, kw_only dataclass with strict validation bounds); the rest are plain
builders so chemical formulas stay deterministic rather than randomized.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from polyfactory.factories import DataclassFactory

import machwave.core.conversions as conversions
import machwave.models.propellants.categories as categories
import machwave.models.propellants.components as components
import machwave.models.propellants.formulations.biliquid as biliquid_formulations
import machwave.models.propellants.properties as properties

# RocketCEA's built-in "Ethanol" card, liquid at 298.15 K
ROCKETCEA_ETHANOL_ENTHALPY = -66370.0  # [cal/mol]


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
    """Defaults to saturated liquid N2O at 298.15 K."""

    @classmethod
    def build(cls, **overrides: Any) -> components.PropellantComponent:
        temperature = overrides.pop(
            "initial_temperature", components.CEA_REFERENCE_TEMPERATURE
        )
        oxidizer = biliquid_formulations.saturated_liquid_nitrous_oxide(temperature)
        return dataclasses.replace(oxidizer, **overrides)


class FuelComponentFactory:
    """Defaults to Ethanol."""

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

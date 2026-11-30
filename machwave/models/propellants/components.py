"""
Chemical components of a propellant formulation.

Provides classes representing the role and properties of each component.
"""

import dataclasses
import enum

import machwave.core.conversions as conversions

# CEA gives each species its heat of formation at this temperature
CEA_REFERENCE_TEMPERATURE = 298.15  # [K]


class ComponentRole(enum.StrEnum):
    """Role of a chemical component in the propellant formulation."""

    OXIDIZER = "oxidizer"
    FUEL = "fuel"  # Includes binders (HTPB, PBAN, etc.)
    ADDITIVE = "additive"


@dataclasses.dataclass(kw_only=True)
class PropellantComponent:
    """
    Chemical component of a propellant formulation.

    Attributes:
        name: Component name (i.e., "KNO3", "LOX", "HTPB").
        role: Component role (oxidizer, fuel, additive).
        density: Component density [kg/m^3].
        chemical_formula: Element symbols to atom counts (i.e., {"H": 2, "O": 1}).
        enthalpy: Molar enthalpy at `initial_temperature` on the CEA scale [J/mol].
            At 298.15 K it is the standard enthalpy of formation.
        initial_temperature: Initial component temperature before combustion [K].
    """

    name: str
    role: ComponentRole
    density: float
    chemical_formula: dict[str, int]
    enthalpy: float
    initial_temperature: float = CEA_REFERENCE_TEMPERATURE

    def to_cea_dict(self, *, weight_percent: float) -> dict:
        """
        Convert component to CEA-compatible dictionary format.

        Args:
            weight_percent: Component weight percent in the mixture [%].

        Returns:
            CEA format with name, formula, weight_percent,
            heat_of_formation (cal/mol), temperature [K], and density [g/cc].
        """
        heat_of_formation_cal = conversions.convert_joules_per_mol_to_cal_per_mol(
            self.enthalpy
        )
        density_gcc = conversions.convert_kgm3_to_gcc(self.density)

        return {
            "name": self.name,
            "formula": self.chemical_formula,
            "weight_percent": weight_percent,
            "heat_of_formation": heat_of_formation_cal,
            "temperature": self.initial_temperature,
            "density": density_gcc,
        }

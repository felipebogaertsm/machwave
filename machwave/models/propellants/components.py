"""
Chemical components of a propellant formulation.

Provides classes representing the role and properties of each component.
"""

import dataclasses
import enum

import machwave.core.conversions as conversions

# CEA gives each species its heat of formation at this temperature
CEA_REFERENCE_TEMPERATURE = 298.15  # [K]

# low enough for the real-gas enthalpy to match the ideal gas
_IDEAL_GAS_REFERENCE_PRESSURE = 1.0  # [Pa]

# abridged standard atomic weights, IUPAC 2021 (Prohaska et al., 2022, Table 1)
_ATOMIC_WEIGHTS = {
    "H": 1.008,
    "He": 4.0026,
    "Li": 6.94,
    "Be": 9.0122,
    "B": 10.81,
    "C": 12.011,
    "N": 14.007,
    "O": 15.999,
    "F": 18.998,
    "Na": 22.990,
    "Mg": 24.305,
    "Al": 26.982,
    "Si": 28.085,
    "P": 30.974,
    "S": 32.06,
    "Cl": 35.45,
    "K": 39.098,
    "Fe": 55.845,
}  # [g/mol]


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

    @property
    def molar_mass(self) -> float:
        """
        Molar mass of the chemical formula [kg/mol].

        Raises:
            ValueError: If the formula has an element with no known atomic weight.

        References:
            Prohaska, T., et al. (2022). Standard atomic weights of the elements 2021
            (IUPAC Technical Report). Pure and Applied Chemistry, 94(5), Table 1.
        """
        molar_mass = 0.0
        for element, count in self.chemical_formula.items():
            symbol = element.strip().capitalize()
            if symbol not in _ATOMIC_WEIGHTS:
                raise ValueError(
                    f"no atomic weight for element {element!r} of component "
                    f"'{self.name}', expected one of {sorted(_ATOMIC_WEIGHTS)}"
                )
            molar_mass += count * _ATOMIC_WEIGHTS[symbol]
        return conversions.convert_g_per_mol_to_kg_per_mol(molar_mass)

    @classmethod
    def from_saturated_liquid(
        cls,
        *,
        name: str,
        role: ComponentRole,
        chemical_formula: dict[str, int],
        fluid_name: str,
        gas_heat_of_formation: float,
        initial_temperature: float,
    ) -> "PropellantComponent":
        """
        Build a component as saturated liquid at its tank temperature.

        The enthalpy and density come from CoolProp at `initial_temperature`. They
        do not follow a tank that cools during the burn.

        Args:
            name: Component name.
            role: Component role (oxidizer, fuel, additive).
            chemical_formula: Element symbols to atom counts.
            fluid_name: CoolProp fluid name (i.e., "NitrousOxide").
            gas_heat_of_formation: Heat of formation of the gas in the CEA thermo
                library [J/mol].
            initial_temperature: Liquid temperature in the tank at loading [K].

        Returns:
            Component at the saturated liquid state.

        Raises:
            ValueError: If `initial_temperature` is not between the triple point
                and the critical point of the fluid.
            MissingOptionalDependencyError: If the `liquid` extra is not installed.

        References:
            Gordon, S., & McBride, B. J. (1994). Computer Program for Calculation
            of Complex Chemical Equilibrium Compositions and Applications
            (NASA RP-1311), Eq. 4.2.
        """
        import machwave.services.coolprop as coolprop_service

        fluid = coolprop_service.CoolPropService(fluid_name)
        triple_point_temperature = fluid.get_triple_point_temperature()
        critical_temperature = fluid.get_critical_temperature()
        if not (triple_point_temperature <= initial_temperature < critical_temperature):
            raise ValueError(
                f"{fluid_name} saturated-liquid temperature must be between "
                f"{triple_point_temperature:.2f} K and {critical_temperature:.2f} K, "
                f"got {initial_temperature} K"
            )

        ideal_gas_reference_enthalpy = fluid.get_enthalpy_at_temperature_pressure(
            CEA_REFERENCE_TEMPERATURE, _IDEAL_GAS_REFERENCE_PRESSURE
        )
        liquid_enthalpy = fluid.get_saturated_liquid_enthalpy(initial_temperature)

        return cls(
            name=name,
            role=role,
            density=fluid.get_saturated_liquid_density(initial_temperature),
            chemical_formula=chemical_formula,
            enthalpy=gas_heat_of_formation
            + fluid.get_molar_mass() * (liquid_enthalpy - ideal_gas_reference_enthalpy),
            initial_temperature=initial_temperature,
        )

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

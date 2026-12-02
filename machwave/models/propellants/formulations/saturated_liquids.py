"""Propellant components built as saturated liquid at a tank temperature."""

import machwave.models.propellants.components as propellant_components

# CEA thermo library value, on the same scale as the combustion products
NITROUS_OXIDE_GAS_HEAT_OF_FORMATION = 81600.0  # [J/mol]

# low enough for the real-gas enthalpy to match the ideal gas
_IDEAL_GAS_REFERENCE_PRESSURE = 1.0  # [Pa]


def build_nitrous_oxide(
    temperature: float,
) -> propellant_components.PropellantComponent:
    """
    Build a nitrous oxide oxidizer component as saturated liquid at a tank temperature.

    The enthalpy is the liquid's at `temperature`. A biliquid engine moves it with the
    fluid leaving an oxidizer tank that runs an energy balance.

    Args:
        temperature: Liquid temperature in the tank at loading [K].

    Returns:
        Oxidizer component.

    Raises:
        ValueError: If `temperature` is not between the triple point and the
            critical point of nitrous oxide.
        MissingOptionalDependencyError: If the `liquid` extra is not installed.

    References:
        Gordon, S., & McBride, B. J. (1994). Computer Program for Calculation of
        Complex Chemical Equilibrium Compositions and Applications (NASA RP-1311),
        Eq. 4.2.
    """
    import machwave.services.coolprop as coolprop_service

    fluid = coolprop_service.CoolPropService("NitrousOxide")
    triple_point_temperature = fluid.get_triple_point_temperature()
    critical_temperature = fluid.get_critical_temperature()
    if not (triple_point_temperature <= temperature < critical_temperature):
        raise ValueError(
            "Nitrous oxide saturated-liquid temperature must be between "
            f"{triple_point_temperature:.2f} K and {critical_temperature:.2f} K, "
            f"got {temperature} K"
        )

    molar_mass = fluid.get_molar_mass()
    ideal_gas_reference_enthalpy = fluid.get_enthalpy_at_temperature_pressure(
        propellant_components.CEA_REFERENCE_TEMPERATURE, _IDEAL_GAS_REFERENCE_PRESSURE
    )
    liquid_enthalpy = fluid.get_saturated_liquid_enthalpy(temperature)
    enthalpy = NITROUS_OXIDE_GAS_HEAT_OF_FORMATION + molar_mass * (
        liquid_enthalpy - ideal_gas_reference_enthalpy
    )

    return propellant_components.PropellantComponent(
        name="N2O(L)",
        role=propellant_components.ComponentRole.OXIDIZER,
        density=fluid.get_saturated_liquid_density(temperature),
        chemical_formula={"N": 2, "O": 1},
        enthalpy=enthalpy,
        initial_temperature=temperature,
    )

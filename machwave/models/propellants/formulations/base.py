"""Base formulation loader with JSON support."""

import json
from pathlib import Path

from .. import categories as propellant_categories
from .. import components as propellant_components
from .. import properties as propellant_properties


def _parse_mixture_type(data: dict) -> propellant_categories.MixtureType:
    """
    Parse and validate mixture_type from JSON data.

    Args:
        data: JSON data dictionary.

    Returns:
        MixtureType enum value.

    Raises:
        ValueError: If mixture_type missing or invalid.
    """
    mixture_type_str = data.get("mixture_type")
    if not mixture_type_str:
        raise ValueError("JSON must contain 'mixture_type' field")

    try:
        return propellant_categories.MixtureType(mixture_type_str.lower())
    except ValueError:
        raise ValueError(
            f"Invalid mixture_type '{mixture_type_str}'. "
            f"Must be one of: {[e.value for e in propellant_categories.MixtureType]}"
        )


def _parse_component(comp_data: dict) -> propellant_components.PropellantComponent:
    """
    Parse single component from JSON data.

    Args:
        comp_data: Component dictionary from JSON.

    Returns:
        PropellantComponent instance.

    Raises:
        ValueError: If component role invalid.
        KeyError: If required fields missing.
    """
    role_str = comp_data["role"].lower()
    try:
        role = propellant_components.ComponentRole(role_str)
    except ValueError:
        raise ValueError(
            f"Invalid component role '{role_str}'. "
            f"Must be one of: {[e.value for e in propellant_components.ComponentRole]}"
        )

    return propellant_components.PropellantComponent(
        name=comp_data["name"],
        role=role,
        density=comp_data["density"],
        chemical_formula=comp_data["chemical_formula"],
        enthalpy=comp_data["enthalpy"],
        initial_temperature=comp_data.get("temperature", 298.15),
    )


def _parse_properties(
    data: dict,
) -> propellant_properties.ThermochemicalProperties | None:
    """
    Parse thermochemical properties from JSON data.

    Args:
        data: JSON data dictionary.

    Returns:
        ThermochemicalProperties instance or None if not present.

    Raises:
        KeyError: If required property fields missing.
    """
    if "properties" not in data:
        return None

    props_data = data["properties"]
    return propellant_properties.ThermochemicalProperties(
        k_chamber=props_data["k_chamber"],
        k_exhaust=props_data["k_exhaust"],
        adiabatic_flame_temperature=props_data["adiabatic_flame_temperature"],
        molecular_weight_chamber=props_data["molecular_weight_chamber"],
        molecular_weight_exhaust=props_data["molecular_weight_exhaust"],
        i_sp_frozen=props_data["i_sp_frozen"],
        i_sp_shifting=props_data["i_sp_shifting"],
        qsi_chamber=props_data["qsi_chamber"],
        qsi_exhaust=props_data["qsi_exhaust"],
    )


def _create_solid_propellant(data: dict) -> propellant_categories.SolidPropellant:
    """
    Create a solid propellant from JSON data.

    Args:
        data: JSON data dictionary, with the fields of `SolidPropellant`.

    Returns:
        `SolidPropellant` instance.

    Raises:
        PropellantValidationError: If the components or their mass fractions are
            invalid.
        ValueError: If a component role is invalid.
        KeyError: If required fields missing.
    """
    components_data = data.get("components", [])
    return propellant_categories.SolidPropellant(
        name=data["name"],
        components=[
            _parse_component(component_data) for component_data in components_data
        ],
        mass_fractions=[
            component_data["mass_fraction"] for component_data in components_data
        ],
        properties=_parse_properties(data),
        burn_rate_map=data.get("burn_rate_map", data.get("burn_rate", [])),
    )


def _create_biliquid_propellant(
    data: dict,
) -> propellant_categories.BiliquidPropellant:
    """
    Create a biliquid propellant from JSON data.

    Args:
        data: JSON data dictionary, with the fields of `BiliquidPropellant`.

    Returns:
        `BiliquidPropellant` instance.

    Raises:
        PropellantValidationError: If the components are not one oxidizer and one
            fuel.
        ValueError: If a component role is invalid.
        KeyError: If required fields missing.
    """
    return propellant_categories.BiliquidPropellant(
        name=data["name"],
        components=[
            _parse_component(component_data)
            for component_data in data.get("components", [])
        ],
        oxidizer_to_fuel_ratio=data.get("oxidizer_to_fuel_ratio"),
    )


def _create_hybrid_propellant(data: dict) -> propellant_categories.HybridPropellant:
    """
    Create a hybrid propellant from JSON data.

    Args:
        data: JSON data dictionary, with the fields of `HybridPropellant`.

    Returns:
        `HybridPropellant` instance.

    Raises:
        PropellantValidationError: If the components, the regression rate
            coefficients or their range are invalid.
        ValueError: If a component role is invalid.
        KeyError: If required fields missing.
    """
    solid_components_data = data["solid_components"]
    return propellant_categories.HybridPropellant(
        name=data["name"],
        fluid_component=_parse_component(data["fluid_component"]),
        solid_components=[
            _parse_component(comp_data) for comp_data in solid_components_data
        ],
        solid_mass_fractions=[
            comp_data["mass_fraction"] for comp_data in solid_components_data
        ],
        regression_rate_coefficient=data["regression_rate_coefficient"],
        regression_rate_exponent=data["regression_rate_exponent"],
        min_fluid_mass_flux=data["min_fluid_mass_flux"],
        max_fluid_mass_flux=data["max_fluid_mass_flux"],
    )


def get_propellant_from_json(
    filepath: str | Path,
) -> (
    propellant_categories.SolidPropellant
    | propellant_categories.BiliquidPropellant
    | propellant_categories.HybridPropellant
):
    """
    Load propellant formulation from JSON file.

    Args:
        filepath: Path to JSON file.

    Returns:
        SolidPropellant, BiliquidPropellant or HybridPropellant instance.

    Raises:
        ValueError: If JSON data invalid.
        PropellantValidationError: If the propellant is invalid.
        FileNotFoundError: If file doesn't exist.
    """
    filepath = Path(filepath)

    if not filepath.exists():
        raise FileNotFoundError(f"Propellant JSON file not found: {filepath}")

    with open(filepath, "r") as f:
        data = json.load(f)

    match _parse_mixture_type(data):
        case propellant_categories.MixtureType.SOLID:
            return _create_solid_propellant(data)
        case propellant_categories.MixtureType.BILIQUID:
            return _create_biliquid_propellant(data)
        case propellant_categories.MixtureType.HYBRID:
            return _create_hybrid_propellant(data)

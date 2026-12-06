"""Thermochemical service wrapper around `rocketcea` (NASA CEA)."""

import dataclasses
import enum
import re
import typing
import warnings
from uuid import uuid4

import machwave.common.extras as extras
import machwave.core.conversions as conversions

if typing.TYPE_CHECKING:
    from rocketcea.cea_obj import CEA_Obj

# trailing phase tag such as (L), (cr), (a) or (II); (g) marks a gas
_CONDENSED_SPECIES_PATTERN = re.compile(r"\((?!g\))[^()]+\)$")
# station order of get_SpeciesMassFractions: injector face, chamber, throat, exit
_CHAMBER_STATION_INDEX = 1
_EXIT_STATION_INDEX = 3
# the flame temperature does not depend on the expansion ratio
_FLAME_TEMPERATURE_EXPANSION_RATIO = 8.0


class ReactantType(enum.StrEnum):
    """CEA keyword that opens a reactant card."""

    PROPELLANT = "name"
    OXIDIZER = "oxid"
    FUEL = "fuel"


class CEAFallback(enum.StrEnum):
    """Substitute the service used where CEA returned no usable value."""

    EXHAUST_ISENTROPIC_EXPONENT_FROM_EQUILIBRIUM = (
        "CEA returned a frozen exit isentropic exponent at or below 1, so the "
        "equilibrium exit isentropic exponent and molecular weight are used"
    )
    EXHAUST_ISENTROPIC_EXPONENT_FROM_THROAT = (
        "CEA returned frozen and equilibrium exit isentropic exponents at or below "
        "1, so the throat isentropic exponent and molecular weight are used"
    )
    FROZEN_SPECIFIC_IMPULSE_FROM_SHIFTING = (
        "CEA returned no frozen specific impulse, so the shifting value is used"
    )
    CONDENSED_PHASE_CONTENT_SET_TO_ZERO = (
        "CEA failed to return the species mass fractions, so the condensed phase "
        "content is zero"
    )


@dataclasses.dataclass(frozen=True, kw_only=True)
class CEAEvaluation:
    """
    Combustion products evaluated by CEA, in SI units.

    Attributes:
        adiabatic_flame_temperature: Chamber temperature [K].
        chamber_molecular_weight: Chamber molecular weight [kg/mol].
        chamber_isentropic_exponent: Chamber isentropic exponent.
        exhaust_molecular_weight: Exit molecular weight, frozen expansion [kg/mol].
        exhaust_isentropic_exponent: Exit isentropic exponent, frozen expansion.
        frozen_specific_impulse: Frozen expansion specific impulse [s].
        shifting_specific_impulse: Shifting equilibrium specific impulse [s].
        chamber_condensed_phase_content: Chamber condensed phase [mol/100 g].
        exhaust_condensed_phase_content: Exit condensed phase [mol/100 g].
        fallbacks: Substitutes used where CEA returned no usable value.
    """

    adiabatic_flame_temperature: float
    chamber_molecular_weight: float
    chamber_isentropic_exponent: float
    exhaust_molecular_weight: float
    exhaust_isentropic_exponent: float
    frozen_specific_impulse: float
    shifting_specific_impulse: float
    chamber_condensed_phase_content: float
    exhaust_condensed_phase_content: float
    fallbacks: frozenset[CEAFallback] = frozenset()


class _CombustionKeywords(typing.TypedDict):
    Pc: float
    MR: typing.NotRequired[float]


class _ExpansionKeywords(_CombustionKeywords):
    eps: float


class _CompositionKeywords(_ExpansionKeywords):
    frozen: int


@dataclasses.dataclass(frozen=True)
class _CEAArguments:
    mixture_ratio: float | None
    combustion: _CombustionKeywords
    expansion: _ExpansionKeywords
    shifting: _CompositionKeywords
    frozen: _CompositionKeywords


def normalize_custom_propellant_name(name: str) -> str:
    """
    Normalize a custom propellant name for RocketCEA registration.

    RocketCEA internally sanitizes propellant identifiers; registering a name
    containing characters like `-` or `(` can cause lookups to fail later if
    RocketCEA normalizes it differently.

    Notes:
        Use this for custom propellant registration (`propName`), not for
        built-in oxidizer/fuel names (`oxName`/`fuelName`), which can be
        case-sensitive.
    """
    normalized = name.strip().upper()
    normalized = re.sub(r"\s+", "_", normalized)
    normalized = re.sub(r"[^A-Z0-9_]", "_", normalized)
    normalized = re.sub(r"_+", "_", normalized).strip("_")
    if not normalized:
        raise ValueError("Propellant name cannot be empty")
    return normalized


def generate_card_string(
    components: list[dict], *, reactant_type: ReactantType = ReactantType.PROPELLANT
) -> str:
    """
    Generate CEA card string from component list.

    Args:
        components: Components in the format of `PropellantComponent.to_cea_dict`.
        reactant_type: CEA reactant keyword. `PROPELLANT` for a solid or
            monopropellant. `OXIDIZER` or `FUEL` for the cards of a biliquid, so
            that CEA applies the mixture ratio between them.

    Returns:
        CEA card string.

    Raises:
        ValueError: If no components are given.
    """
    if not components:
        raise ValueError("No components provided")

    card_lines = []
    for comp in components:
        formula_str = " ".join(
            f"{elem} {count}" for elem, count in comp["formula"].items()
        )
        line = (
            f"{reactant_type.value} {comp['name']}  {formula_str}  "
            f"wt%={comp['weight_percent']:.1f}"
        )
        card_lines.append(line)

        thermo_line = (
            f"h,cal={comp['heat_of_formation']:.1f}  "
            f"t(k)={comp['temperature']:.2f}  "
            f"rho,g/cc={comp['density']:.4f}"
        )
        card_lines.append(thermo_line)

    return "\n".join(card_lines)


def create_cea_service(
    propellant_name: str | None = None,
    card_string: str | None = None,
    oxidizer_name: str | None = None,
    oxidizer_card_string: str | None = None,
    fuel_name: str | None = None,
    fuel_card_string: str | None = None,
    oxidizer_to_fuel_ratio: float | None = None,
    has_condensed_phase: bool = True,
) -> "RocketCEAService":
    """
    Create a `RocketCEAService` and register propellants if needed.

    Handles registering custom propellants, oxidizers, and fuels with RocketCEA
    and returns a thin service wrapper. Supported configurations:

    1. Solid or monopropellant: `propellant_name` (plus optional `card_string`).
    2. Biliquid: `oxidizer_name` and `fuel_name` (plus optional card strings).
    3. Custom biliquid: custom oxidizer/fuel via card strings.

    Args:
        propellant_name: Solid or monoliquid propellant name.
        card_string: CEA card string for a custom solid/monopropellant.
        oxidizer_name: Oxidizer name for a biliquid propellant.
        oxidizer_card_string: CEA card string for a custom oxidizer.
        fuel_name: Fuel name for a biliquid propellant.
        fuel_card_string: CEA card string for a custom fuel.
        oxidizer_to_fuel_ratio: O/F ratio for a biliquid propellant.
        has_condensed_phase: Whether the propellant can form a condensed combustion
            phase. When False, condensed phase queries are assumed 0.

    Returns:
        Configured `RocketCEAService` instance.

    Raises:
        ValueError: If configuration is invalid or registration/creation fails.
        MissingOptionalDependencyError: If the `cea` extra is not installed.
    """
    rocketcea_cea_obj = extras.require("rocketcea.cea_obj", extras.CEA)

    effective_propellant_name = propellant_name
    if card_string and propellant_name:
        effective_propellant_name = f"{propellant_name}__{uuid4().hex[:8]}"
        try:
            rocketcea_cea_obj.add_new_propellant(effective_propellant_name, card_string)
        except Exception as e:
            raise ValueError(
                f"Failed to register propellant '{propellant_name}': {e}"
            ) from e

    effective_oxidizer_name = oxidizer_name
    if oxidizer_card_string and oxidizer_name:
        effective_oxidizer_name = f"{oxidizer_name}__{uuid4().hex[:8]}"
        try:
            rocketcea_cea_obj.add_new_oxidizer(
                effective_oxidizer_name, oxidizer_card_string
            )
        except Exception as e:
            raise ValueError(
                f"Failed to register oxidizer '{oxidizer_name}': {e}"
            ) from e

    effective_fuel_name = fuel_name
    if fuel_card_string and fuel_name:
        effective_fuel_name = f"{fuel_name}__{uuid4().hex[:8]}"
        try:
            rocketcea_cea_obj.add_new_fuel(effective_fuel_name, fuel_card_string)
        except Exception as e:
            raise ValueError(f"Failed to register fuel '{fuel_name}': {e}") from e

    # Create CEA object
    cea_obj: "CEA_Obj"
    if oxidizer_name and fuel_name:
        assert effective_oxidizer_name is not None
        assert effective_fuel_name is not None
        try:
            cea_obj = rocketcea_cea_obj.CEA_Obj(
                oxName=effective_oxidizer_name, fuelName=effective_fuel_name
            )
        except Exception as e:
            raise ValueError(
                f"Failed to create CEA object for oxidizer '{oxidizer_name}' "
                f"and fuel '{fuel_name}'. Ensure they exist or provide card strings: {e}"
            ) from e
    elif propellant_name:
        assert effective_propellant_name is not None
        try:
            cea_obj = rocketcea_cea_obj.CEA_Obj(propName=effective_propellant_name)
        except Exception as e:
            raise ValueError(
                f"Failed to create CEA object for propellant '{propellant_name}'. "
                f"Ensure propellant exists or provide card_string: {e}"
            ) from e
    else:
        raise ValueError(
            "Must provide either propellant_name or (oxidizer_name and fuel_name)"
        )

    return RocketCEAService(cea_obj, oxidizer_to_fuel_ratio, has_condensed_phase)


class RocketCEAService:
    """
    Thin wrapper around RocketCEA `CEA_Obj` for thermochemical queries.

    Use `create_cea_service()` to instantiate with custom propellants.
    """

    def __init__(
        self,
        cea_obj: "CEA_Obj",
        oxidizer_to_fuel_ratio: float | None = None,
        has_condensed_phase: bool = True,
    ):
        """
        Initialize the service from a configured `CEA_Obj`.

        Args:
            cea_obj: RocketCEA `CEA_Obj` instance.
            oxidizer_to_fuel_ratio: O/F ratio for biliquid propellants
                (optional).
            has_condensed_phase: Whether the propellant can form a condensed combustion
                phase. When False, condensed phase queries are assumed 0.
        """
        self.cea_obj = cea_obj
        self.oxidizer_to_fuel_ratio = oxidizer_to_fuel_ratio
        self.has_condensed_phase = has_condensed_phase

    def evaluate(
        self,
        chamber_pressure: float,
        expansion_ratio: float,
        mixture_ratio: float | None = None,
    ) -> CEAEvaluation:
        """
        Evaluate the combustion products at the given conditions.

        The frozen values keep the chamber composition through the whole expansion.
        Where CEA returns no usable value, a substitute is used and recorded in
        `CEAEvaluation.fallbacks`.

        Args:
            chamber_pressure: Chamber pressure [Pa].
            expansion_ratio: Nozzle expansion ratio.
            mixture_ratio: Oxidizer to fuel mass ratio. Defaults to the ratio given
                to the service, or none for a solid propellant.

        Returns:
            Thermochemical properties in SI units, with the fallbacks used.
        """
        arguments = self._build_arguments(
            chamber_pressure, expansion_ratio, mixture_ratio
        )
        fallbacks: set[CEAFallback] = set()

        flame_temperature_rankine = self.cea_obj.get_Tcomb(**arguments.combustion)
        chamber_molecular_weight_g_per_mol, chamber_isentropic_exponent = (
            self.cea_obj.get_Chamber_MolWt_gamma(**arguments.expansion)
        )

        exhaust_molecular_weight_g_per_mol, exhaust_isentropic_exponent = (
            self.cea_obj.get_exit_MolWt_gamma(**arguments.frozen)
        )
        # rocketcea can return an exponent of 0 for the frozen exit of a custom card
        if exhaust_isentropic_exponent <= 1.0:
            exhaust_molecular_weight_g_per_mol, exhaust_isentropic_exponent = (
                self.cea_obj.get_exit_MolWt_gamma(**arguments.shifting)
            )
            fallback = CEAFallback.EXHAUST_ISENTROPIC_EXPONENT_FROM_EQUILIBRIUM
            if exhaust_isentropic_exponent <= 1.0:
                exhaust_molecular_weight_g_per_mol, exhaust_isentropic_exponent = (
                    self.cea_obj.get_Throat_MolWt_gamma(**arguments.expansion)
                )
                fallback = CEAFallback.EXHAUST_ISENTROPIC_EXPONENT_FROM_THROAT
            fallbacks.add(fallback)

        frozen_specific_impulse = self.cea_obj.get_Isp(**arguments.frozen)
        shifting_specific_impulse = self.cea_obj.get_Isp(**arguments.shifting)
        if arguments.mixture_ratio is None and frozen_specific_impulse <= 0.0:
            frozen_specific_impulse = shifting_specific_impulse
            fallbacks.add(CEAFallback.FROZEN_SPECIFIC_IMPULSE_FROM_SHIFTING)

        chamber_condensed_phase_content, exhaust_condensed_phase_content = (
            self._compute_condensed_phase_content(arguments, fallbacks)
        )

        return CEAEvaluation(
            adiabatic_flame_temperature=conversions.convert_rankine_to_kelvin(
                flame_temperature_rankine
            ),
            chamber_molecular_weight=conversions.convert_g_per_mol_to_kg_per_mol(
                chamber_molecular_weight_g_per_mol
            ),
            chamber_isentropic_exponent=chamber_isentropic_exponent,
            exhaust_molecular_weight=conversions.convert_g_per_mol_to_kg_per_mol(
                exhaust_molecular_weight_g_per_mol
            ),
            exhaust_isentropic_exponent=exhaust_isentropic_exponent,
            frozen_specific_impulse=frozen_specific_impulse,
            shifting_specific_impulse=shifting_specific_impulse,
            chamber_condensed_phase_content=chamber_condensed_phase_content,
            exhaust_condensed_phase_content=exhaust_condensed_phase_content,
            fallbacks=frozenset(fallbacks),
        )

    def _build_arguments(
        self,
        chamber_pressure: float,
        expansion_ratio: float,
        mixture_ratio: float | None,
    ) -> _CEAArguments:
        resolved_mixture_ratio = (
            mixture_ratio if mixture_ratio is not None else self.oxidizer_to_fuel_ratio
        )
        combustion: _CombustionKeywords = {
            "Pc": conversions.convert_pa_to_psi(chamber_pressure)
        }
        if resolved_mixture_ratio is not None:
            combustion["MR"] = resolved_mixture_ratio
        expansion: _ExpansionKeywords = {**combustion, "eps": expansion_ratio}
        return _CEAArguments(
            mixture_ratio=resolved_mixture_ratio,
            combustion=combustion,
            expansion=expansion,
            shifting={**expansion, "frozen": 0},
            frozen={**expansion, "frozen": 1},
        )

    def _compute_condensed_phase_content(
        self, arguments: _CEAArguments, fallbacks: set[CEAFallback]
    ) -> tuple[float, float]:
        if not self.has_condensed_phase:
            return 0.0, 0.0

        try:
            molar_masses_g_per_mol, mass_fractions = (
                self.cea_obj.get_SpeciesMassFractions(**arguments.shifting)
            )
        except Exception:
            fallbacks.add(CEAFallback.CONDENSED_PHASE_CONTENT_SET_TO_ZERO)
            return 0.0, 0.0

        chamber_content = 0.0
        exhaust_content = 0.0
        for species_name, fractions in mass_fractions.items():
            if not _CONDENSED_SPECIES_PATTERN.search(species_name):
                continue
            molar_mass_g_per_mol = molar_masses_g_per_mol[species_name]
            chamber_content += conversions.convert_mass_fraction_to_mol_per_100_g(
                fractions[_CHAMBER_STATION_INDEX], molar_mass_g_per_mol
            )
            exhaust_content += conversions.convert_mass_fraction_to_mol_per_100_g(
                fractions[_EXIT_STATION_INDEX], molar_mass_g_per_mol
            )
        return chamber_content, exhaust_content

    def get_adiabatic_flame_temperature(
        self, chamber_pressure: float, mixture_ratio: float | None = None
    ) -> float:
        """Deprecated, use `evaluate`. Adiabatic flame temperature [K]."""
        _warn_deprecated("get_adiabatic_flame_temperature")
        return self.evaluate(
            chamber_pressure, _FLAME_TEMPERATURE_EXPANSION_RATIO, mixture_ratio
        ).adiabatic_flame_temperature

    def get_chamber_properties(
        self,
        chamber_pressure: float,
        expansion_ratio: float,
        mixture_ratio: float | None = None,
    ) -> tuple[float, float]:
        """Deprecated, use `evaluate`. Chamber molecular weight [kg/mol], exponent."""
        _warn_deprecated("get_chamber_properties")
        evaluation = self.evaluate(chamber_pressure, expansion_ratio, mixture_ratio)
        return (
            evaluation.chamber_molecular_weight,
            evaluation.chamber_isentropic_exponent,
        )

    def get_exhaust_properties(
        self,
        chamber_pressure: float,
        expansion_ratio: float,
        mixture_ratio: float | None = None,
    ) -> tuple[float, float]:
        """Deprecated, use `evaluate`. Exit molecular weight [kg/mol], exponent."""
        _warn_deprecated("get_exhaust_properties")
        evaluation = self.evaluate(chamber_pressure, expansion_ratio, mixture_ratio)
        return (
            evaluation.exhaust_molecular_weight,
            evaluation.exhaust_isentropic_exponent,
        )

    def get_specific_impulse(
        self,
        chamber_pressure: float,
        expansion_ratio: float,
        mixture_ratio: float | None = None,
    ) -> tuple[float, float]:
        """Deprecated, use `evaluate`. Frozen and shifting specific impulse [s]."""
        _warn_deprecated("get_specific_impulse")
        evaluation = self.evaluate(chamber_pressure, expansion_ratio, mixture_ratio)
        return (
            evaluation.frozen_specific_impulse,
            evaluation.shifting_specific_impulse,
        )

    def get_condensed_phase_content(
        self,
        chamber_pressure: float,
        expansion_ratio: float,
        mixture_ratio: float | None = None,
    ) -> tuple[float, float]:
        """Deprecated, use `evaluate`. Chamber and exhaust content [mol/100 g]."""
        _warn_deprecated("get_condensed_phase_content")
        evaluation = self.evaluate(chamber_pressure, expansion_ratio, mixture_ratio)
        return (
            evaluation.chamber_condensed_phase_content,
            evaluation.exhaust_condensed_phase_content,
        )


def _warn_deprecated(method_name: str) -> None:
    warnings.warn(
        f"RocketCEAService.{method_name} is deprecated. Use RocketCEAService.evaluate.",
        DeprecationWarning,
        stacklevel=3,
    )

import abc
import enum
import functools
import typing
import warnings
from collections.abc import Sequence

from .. import components as propellant_components
from .. import properties as propellant_properties

if typing.TYPE_CHECKING:
    import machwave.services.cea as cea_service

# Elements that keep their CEA combustion products gaseous at chamber conditions
# (above 1000K and 10 bar)
GASEOUS_ONLY_ELEMENTS = frozenset(
    {"H", "C", "N", "O", "F", "CL", "BR", "I", "HE", "NE", "AR", "KR", "XE"}
)

MASS_FRACTION_SUM_TOLERANCE = 1e-6


class PropellantValidationError(Exception):
    """Raised when propellant validation fails."""

    def __init__(self, message: str):
        """
        Initialize with a description of the validation error.

        Args:
            message: Description of the validation error.
        """
        super().__init__(f"Propellant validation error: {message}")


class MixtureType(enum.StrEnum):
    """Type of propellant mixture."""

    SOLID = "solid"
    BILIQUID = "biliquid"
    HYBRID = "hybrid"


def check_mass_fractions(
    description: str,
    components: Sequence[propellant_components.PropellantComponent],
    mass_fractions: Sequence[float],
) -> None:
    """
    Check the mass fractions of a solid mixture.

    Args:
        description: Propellant the mixture belongs to, as it opens the message.
        components: Components of the mixture.
        mass_fractions: Mass fractions aligned with `components`.

    Raises:
        PropellantValidationError: If the lengths differ, a fraction is negative, or
            the fractions do not sum to 1.0.
    """
    if len(mass_fractions) != len(components):
        raise PropellantValidationError(
            f"{description} `mass_fractions` length must match components length"
        )
    if any(mass_fraction < 0 for mass_fraction in mass_fractions):
        raise PropellantValidationError(
            f"{description} `mass_fractions` must be non-negative"
        )
    mass_fraction_sum = sum(mass_fractions)
    if abs(mass_fraction_sum - 1.0) > MASS_FRACTION_SUM_TOLERANCE:
        raise PropellantValidationError(
            f"{description} `mass_fractions` must sum to 1.0 (got "
            f"{mass_fraction_sum:.6f})"
        )


def get_ideal_density(
    components: Sequence[propellant_components.PropellantComponent],
    mass_fractions: Sequence[float],
) -> float:
    """
    Return the density of a solid mixture without voids.

    Takes the harmonic mean of the component densities, weighted by mass.

    Args:
        components: Components of the mixture.
        mass_fractions: Mass fractions aligned with `components`.

    Returns:
        Density of the mixture [kg/m^3].
    """
    return 1.0 / sum(
        mass_fraction / component.density
        for component, mass_fraction in zip(components, mass_fractions)
    )


class Propellant(abc.ABC):
    """Base class for propellant formulations."""

    mixture_type: MixtureType

    # Chamber pressure is quantized to this width [Pa] before evaluation.
    CHAMBER_PRESSURE_QUANTIZATION_PA: float = 200.0

    # Mixture ratio (O/F) is quantized to this width before evaluation.
    MIXTURE_RATIO_QUANTIZATION: float = 1e-3

    def __init__(
        self,
        name: str,
        components: list[propellant_components.PropellantComponent] | None = None,
    ):
        """
        Initialize a propellant.

        Args:
            name: Propellant name.
            components: Chemical components. If None, defaults to empty list.
        """
        self.name = name
        self.components = list(components or [])
        self._evaluation_cache: dict = {}
        self._warned_fallbacks: set["cea_service.CEAFallback"] = set()

    @functools.cached_property
    def thermochemical_service(self) -> "cea_service.RocketCEAService":
        """Get thermochemical service, cached."""
        return self._get_thermochemical_service()

    @property
    def has_condensed_phase(self) -> bool:
        """
        Whether this propellant can form a condensed combustion phase.

        A propellant built solely from elements in `GASEOUS_ONLY_ELEMENTS` cannot form a
        condensed phase.
        """
        return any(
            element.strip().upper() not in GASEOUS_ONLY_ELEMENTS
            for component in self.components
            for element in component.chemical_formula
        )

    @abc.abstractmethod
    def _validate_components(self):
        """
        Validate components meet propellant type requirements.

        Raises:
            PropellantValidationError: If validation fails.
        """
        pass

    @abc.abstractmethod
    def _get_thermochemical_service(self) -> "cea_service.RocketCEAService":
        """
        Create thermochemical service for this propellant.

        Implemented for every subclass of propellant category, based on how the CEA
        object is constructed (from components, from properties, others).

        Returns:
            RocketCEAService instance.

        Raises:
            PropellantValidationError: If service creation fails.
        """
        pass

    def _compute_thermochemical_properties(
        self,
        chamber_pressure: float,
        expansion_ratio: float,
        mixture_ratio: float | None,
    ) -> propellant_properties.ThermochemicalProperties:
        """
        Query the thermochemical service at the given conditions.

        Warns:
            UserWarning: The first time the service falls back to a substitute
                value of each kind for this propellant.
        """
        evaluation = self.thermochemical_service.evaluate(
            chamber_pressure=chamber_pressure,
            expansion_ratio=expansion_ratio,
            mixture_ratio=mixture_ratio,
        )
        for fallback in sorted(evaluation.fallbacks - self._warned_fallbacks):
            warnings.warn(f"{self.name}: {fallback.value}.", stacklevel=3)
            self._warned_fallbacks.add(fallback)

        return propellant_properties.ThermochemicalProperties(
            k_chamber=evaluation.chamber_isentropic_exponent,
            k_exhaust=evaluation.exhaust_isentropic_exponent,
            adiabatic_flame_temperature=evaluation.adiabatic_flame_temperature,
            molecular_weight_chamber=evaluation.chamber_molecular_weight,
            molecular_weight_exhaust=evaluation.exhaust_molecular_weight,
            i_sp_frozen=evaluation.frozen_specific_impulse,
            i_sp_shifting=evaluation.shifting_specific_impulse,
            qsi_chamber=evaluation.chamber_condensed_phase_content,
            qsi_exhaust=evaluation.exhaust_condensed_phase_content,
        )

    def evaluate(
        self,
        chamber_pressure: float,
        expansion_ratio: float = 8.0,
        mixture_ratio: float | None = None,
    ) -> propellant_properties.ThermochemicalProperties:
        """
        Evaluate thermochemical properties at given conditions.

        Chamber pressure is quantized to `CHAMBER_PRESSURE_QUANTIZATION_PA` and
        mixture ratio to `MIXTURE_RATIO_QUANTIZATION`; the result is cached per
        `(chamber_pressure, expansion_ratio, mixture_ratio)`.

        Args:
            chamber_pressure: Chamber pressure [Pa].
            expansion_ratio: Nozzle area ratio (Ae/At).
            mixture_ratio: Ratio of the propellant mixture.

        Returns:
            ThermochemicalProperties.

        Raises:
            ValueError: If evaluation fails.
            MissingOptionalDependencyError: If the `cea` extra is not installed.
        """
        quantized_chamber_pressure = (
            round(chamber_pressure / self.CHAMBER_PRESSURE_QUANTIZATION_PA)
            * self.CHAMBER_PRESSURE_QUANTIZATION_PA
        )
        quantized_mixture_ratio = (
            round(mixture_ratio / self.MIXTURE_RATIO_QUANTIZATION)
            * self.MIXTURE_RATIO_QUANTIZATION
            if mixture_ratio is not None
            else None
        )
        cache_key = (
            quantized_chamber_pressure,
            expansion_ratio,
            quantized_mixture_ratio,
        )
        cached_properties = self._evaluation_cache.get(cache_key)
        if cached_properties is not None:
            return cached_properties

        properties = self._compute_thermochemical_properties(
            chamber_pressure=quantized_chamber_pressure,
            expansion_ratio=expansion_ratio,
            mixture_ratio=quantized_mixture_ratio,
        )
        self._evaluation_cache[cache_key] = properties
        return properties

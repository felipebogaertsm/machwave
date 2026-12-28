import dataclasses

from .. import components as propellant_components
from . import base as propellant_base

MASS_FRACTION_SUM_TOLERANCE = 1e-6


@dataclasses.dataclass(frozen=True, kw_only=True)
class SolidMixture:
    """
    Solid components mixed in fixed mass fractions.

    Attributes:
        components: Components of the mixture.
        mass_fractions: Mass fractions aligned with `components`. Must sum to 1.0.
    """

    components: list[propellant_components.PropellantComponent]
    mass_fractions: list[float]

    def __post_init__(self) -> None:
        """
        Copy the lists and validate the mass fractions.

        Raises:
            PropellantValidationError: If there is no component, the lengths differ, a
                fraction is negative, or the fractions do not sum to 1.0.
        """
        object.__setattr__(self, "components", list(self.components))
        object.__setattr__(self, "mass_fractions", list(self.mass_fractions))

        if not self.components:
            raise propellant_base.PropellantValidationError(
                "a solid mixture requires at least one component"
            )
        description = "solid mixture of " + ", ".join(
            component.name for component in self.components
        )
        if len(self.mass_fractions) != len(self.components):
            raise propellant_base.PropellantValidationError(
                f"{description}: `mass_fractions` length must match components length"
            )
        if any(mass_fraction < 0 for mass_fraction in self.mass_fractions):
            raise propellant_base.PropellantValidationError(
                f"{description}: `mass_fractions` must be non-negative"
            )
        mass_fraction_sum = sum(self.mass_fractions)
        if abs(mass_fraction_sum - 1.0) > MASS_FRACTION_SUM_TOLERANCE:
            raise propellant_base.PropellantValidationError(
                f"{description}: `mass_fractions` must sum to 1.0 (got "
                f"{mass_fraction_sum:.6f})"
            )

    @property
    def ideal_density(self) -> float:
        """
        Return the density of the mixture without voids [kg/m^3].

        Takes the harmonic mean of the component densities, weighted by mass.
        """
        return 1.0 / sum(
            mass_fraction / component.density
            for component, mass_fraction in zip(self.components, self.mass_fractions)
        )

    def to_cea_reactants(self) -> list[dict]:
        """Return every component in the format of `generate_card_string`."""
        return [
            component.to_cea_dict(weight_percent=mass_fraction * 100.0)
            for component, mass_fraction in zip(self.components, self.mass_fractions)
        ]

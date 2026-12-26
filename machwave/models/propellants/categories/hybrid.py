import typing
import warnings

from .. import components as propellant_components
from .. import properties as propellant_properties
from . import base as propellant_base

if typing.TYPE_CHECKING:
    import machwave.services.cea as cea_service

_SOLID_ROLE_BY_FLUID_ROLE = {
    propellant_components.ComponentRole.OXIDIZER: (
        propellant_components.ComponentRole.FUEL
    ),
    propellant_components.ComponentRole.FUEL: (
        propellant_components.ComponentRole.OXIDIZER
    ),
}


class HybridPropellant(propellant_base.Propellant):
    """
    Hybrid propellant with one fluid component and a solid of one or more.

    The role of the fluid component decides the role of the solid, which holds the
    opposite one and may carry additives. The regression rate of the solid follows the
    mass flux of the fluid alone, averaged over the port.

    References:
        Zilliac, G., & Karabeyoglu, M. A. (2006). Hybrid Rocket Fuel Regression Rate
            Data and Modeling. AIAA 2006-4504, Eq. 2.
        Marxman, G. A., Wooldridge, C. E., & Muzzy, R. J. (1963). Fundamentals of
            Hybrid Boundary Layer Combustion. AIAA Preprint 63-505.
    """

    mixture_type = propellant_base.MixtureType.HYBRID

    def __init__(
        self,
        name: str,
        *,
        fluid_component: propellant_components.PropellantComponent,
        solid_components: list[propellant_components.PropellantComponent],
        solid_mass_fractions: list[float],
        regression_rate_coefficient: float,
        regression_rate_exponent: float,
        min_fluid_mass_flux: float,
        max_fluid_mass_flux: float,
    ):
        """
        Initialize a hybrid propellant.

        Args:
            name: Propellant name.
            fluid_component: Oxidizer or fuel fed from the tank.
            solid_components: Components of the grain.
            solid_mass_fractions: Mass fractions aligned with `solid_components`.
                Must sum to 1.0.
            regression_rate_coefficient: Coefficient a of r = a G^n, for r in m/s and
                the fluid mass flux G in kg/(s-m^2).
            regression_rate_exponent: Exponent n of r = a G^n (dimensionless).
            min_fluid_mass_flux: Lowest fluid mass flux of the data the coefficients
                were fitted to [kg/(s-m^2)].
            max_fluid_mass_flux: Highest fluid mass flux of that data [kg/(s-m^2)].

        Raises:
            PropellantValidationError: If the solid does not hold the role opposite to
                the fluid, or if the mass fractions, the coefficients or their range
                are invalid.
        """
        super().__init__(name=name, components=[fluid_component, *solid_components])

        self.fluid_component = fluid_component
        self.solid_components = list(solid_components)
        self.solid_mass_fractions = list(solid_mass_fractions)
        self.regression_rate_coefficient = regression_rate_coefficient
        self.regression_rate_exponent = regression_rate_exponent
        self.min_fluid_mass_flux = min_fluid_mass_flux
        self.max_fluid_mass_flux = max_fluid_mass_flux
        self._has_warned_fluid_mass_flux = False
        self._validate_components()
        self._validate_regression_rate()

    def _validate_components(self):
        """
        Validate the component roles and the mass fractions of the solid.

        Raises:
            PropellantValidationError: If validation fails.
        """
        description = f"Hybrid propellant '{self.name}'"
        fluid_role = self.fluid_component.role
        solid_role = _SOLID_ROLE_BY_FLUID_ROLE.get(fluid_role)
        if solid_role is None:
            raise propellant_base.PropellantValidationError(
                f"{description} fluid component must be an oxidizer or a fuel, got "
                f"{fluid_role}"
            )

        for component in self.solid_components:
            if component.role == fluid_role:
                raise propellant_base.PropellantValidationError(
                    f"{description} solid component '{component.name}' has the role "
                    f"of the fluid component, {fluid_role}"
                )
        if not any(component.role == solid_role for component in self.solid_components):
            raise propellant_base.PropellantValidationError(
                f"{description} requires at least one solid {solid_role} component"
            )

        propellant_base.check_mass_fractions(
            f"{description} solid", self.solid_components, self.solid_mass_fractions
        )

    def _validate_regression_rate(self) -> None:
        """
        Validate the regression rate coefficients and their range.

        Raises:
            PropellantValidationError: If validation fails.
        """
        for quantity in ("regression_rate_coefficient", "regression_rate_exponent"):
            if not getattr(self, quantity) > 0.0:
                raise propellant_base.PropellantValidationError(
                    f"Hybrid propellant '{self.name}' {quantity} must be strictly "
                    f"positive, got {getattr(self, quantity)}"
                )
        if not 0.0 <= self.min_fluid_mass_flux < self.max_fluid_mass_flux:
            raise propellant_base.PropellantValidationError(
                f"Hybrid propellant '{self.name}' fluid mass flux range must be "
                "non-negative and increasing, got "
                f"[{self.min_fluid_mass_flux}, {self.max_fluid_mass_flux}] kg/(s-m^2)"
            )

    def _get_thermochemical_service(self) -> "cea_service.RocketCEAService":
        """
        Create a RocketCEA service with the fluid and the solid as reactants.

        Returns:
            RocketCEAService instance.

        Raises:
            ValueError: If registering the oxidizer or fuel card with CEA, or
                creating the CEA object, fails.
            MissingOptionalDependencyError: If the `cea` extra is not installed.
        """
        import machwave.services.cea as cea_service

        fluid_name = cea_service.normalize_custom_propellant_name(
            self.fluid_component.name
        )
        solid_name = cea_service.normalize_custom_propellant_name(f"{self.name} solid")
        fluid_reactants = [self.fluid_component.to_cea_dict(weight_percent=100.0)]
        solid_reactants = [
            component.to_cea_dict(weight_percent=mass_fraction * 100.0)
            for component, mass_fraction in zip(
                self.solid_components, self.solid_mass_fractions
            )
        ]

        if self.fluid_component.role == propellant_components.ComponentRole.OXIDIZER:
            oxidizer_name, oxidizer_reactants = fluid_name, fluid_reactants
            fuel_name, fuel_reactants = solid_name, solid_reactants
        else:
            oxidizer_name, oxidizer_reactants = solid_name, solid_reactants
            fuel_name, fuel_reactants = fluid_name, fluid_reactants

        return cea_service.create_cea_service(
            oxidizer_name=oxidizer_name,
            oxidizer_card_string=cea_service.generate_card_string(
                oxidizer_reactants, reactant_type=cea_service.ReactantType.OXIDIZER
            ),
            fuel_name=fuel_name,
            fuel_card_string=cea_service.generate_card_string(
                fuel_reactants, reactant_type=cea_service.ReactantType.FUEL
            ),
            has_condensed_phase=self.has_condensed_phase,
        )

    def evaluate(
        self,
        chamber_pressure: float,
        expansion_ratio: float = 8.0,
        mixture_ratio: float | None = None,
    ) -> propellant_properties.ThermochemicalProperties:
        """
        Evaluate thermochemical properties at given conditions.

        Args:
            chamber_pressure: Chamber pressure [Pa].
            expansion_ratio: Nozzle area ratio (Ae/At).
            mixture_ratio: Oxidizer to fuel mass ratio, whichever of them is the
                fluid. Required, because it follows the regression of the grain.

        Returns:
            ThermochemicalProperties.

        Raises:
            ValueError: If `mixture_ratio` is not given or evaluation fails.
            MissingOptionalDependencyError: If the `cea` extra is not installed.
        """
        if mixture_ratio is None:
            raise ValueError(
                f"Hybrid propellant '{self.name}' requires a mixture_ratio"
            )
        return super().evaluate(chamber_pressure, expansion_ratio, mixture_ratio)

    @property
    def ideal_solid_density(self) -> float:
        """Return the ideal density of the solid [kg/m^3], without voids."""
        return propellant_base.get_ideal_density(
            self.solid_components, self.solid_mass_fractions
        )

    def is_fluid_mass_flux_in_range(self, fluid_mass_flux: float) -> bool:
        """
        Whether the regression rate coefficients cover the fluid mass flux.

        Args:
            fluid_mass_flux: Fluid mass flow over the port area [kg/(s-m^2)].

        Returns:
            True if the mass flux is within the range, bounds included.
        """
        return self.min_fluid_mass_flux <= fluid_mass_flux <= self.max_fluid_mass_flux

    def get_regression_rate(self, fluid_mass_flux: float) -> float:
        """
        Return the regression rate of the solid.

        Args:
            fluid_mass_flux: Fluid mass flow over the port area [kg/(s-m^2)].

        Returns:
            Regression rate [m/s]. Zero without flow.

        Raises:
            ValueError: If `fluid_mass_flux` is negative.

        Warns:
            UserWarning: The first time the fluid flows outside the range of the
                coefficients for this propellant.
        """
        if fluid_mass_flux < 0.0:
            raise ValueError(
                f"fluid_mass_flux must be non-negative, got {fluid_mass_flux}"
            )
        if (
            fluid_mass_flux > 0.0
            and not self._has_warned_fluid_mass_flux
            and not self.is_fluid_mass_flux_in_range(fluid_mass_flux)
        ):
            warnings.warn(
                f"{self.name}: fluid mass flux {fluid_mass_flux} kg/(s-m^2) is outside "
                "the range of the regression rate coefficients, "
                f"[{self.min_fluid_mass_flux}, {self.max_fluid_mass_flux}] kg/(s-m^2).",
                stacklevel=2,
            )
            self._has_warned_fluid_mass_flux = True

        return (
            self.regression_rate_coefficient
            * fluid_mass_flux**self.regression_rate_exponent
        )

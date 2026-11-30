from .. import components as propellant_components
from . import base as propellant_base

# each card holds a single reactant
_REACTANT_WEIGHT_PERCENT = 100.0  # [%]


class BiliquidPropellant(propellant_base.Propellant):
    """
    Biliquid propellant with separate oxidizer and fuel.

    CEA sees each component as a reactant built from its formula, enthalpy and
    initial temperature, the same as a solid propellant component.
    """

    mixture_type = propellant_base.MixtureType.BILIQUID

    def __init__(
        self,
        name: str,
        components: list[propellant_components.PropellantComponent] | None = None,
        oxidizer_to_fuel_ratio: float | None = None,
    ):
        """
        Initialize biliquid propellant.

        Args:
            name: Propellant name.
            components: Chemical components (should be exactly 2: oxidizer and fuel).
            oxidizer_to_fuel_ratio: Oxidizer-to-fuel mass ratio for this
                formulation. Used as the default mixture_ratio at the
                thermochemical service layer; callers can override per-call
                via ``evaluate(mixture_ratio=...)``.

        Raises:
            PropellantValidationError: If components do not include exactly
                one oxidizer and one fuel.
        """
        super().__init__(
            name=name,
            components=components,
        )

        self.oxidizer_to_fuel_ratio = oxidizer_to_fuel_ratio
        self._validate_components()

    def _validate_components(self):
        """
        Validate biliquid has exactly 2 components: oxidizer and fuel.

        Raises:
            PropellantValidationError: If validation fails.
        """
        if not self.components or len(self.components) != 2:
            raise propellant_base.PropellantValidationError(
                f"Biliquid propellant '{self.name}' requires exactly two components"
            )

        _ = self._get_fuel()  # check fuel
        _ = self._get_oxidizer()  # check oxidizer

    def _get_fuel(self) -> propellant_components.PropellantComponent:
        """Get the fuel component."""
        for c in self.components:
            if c.role == propellant_components.ComponentRole.FUEL:
                return c
        raise propellant_base.PropellantValidationError(
            f"Biliquid propellant '{self.name}' has no fuel component"
        )

    def _get_oxidizer(self) -> propellant_components.PropellantComponent:
        """Get the oxidizer component."""
        for c in self.components:
            if c.role == propellant_components.ComponentRole.OXIDIZER:
                return c
        raise propellant_base.PropellantValidationError(
            f"Biliquid propellant '{self.name}' has no oxidizer component"
        )

    def _get_thermochemical_service(self):
        """
        Create RocketCEA service for biliquid propellant.

        Returns:
            RocketCEAService instance.

        Raises:
            ValueError: If registering the oxidizer or fuel card with CEA, or
                creating the CEA object, fails.
            MissingOptionalDependencyError: If the `cea` extra is not installed.
        """
        import machwave.services.cea as cea_service

        fuel = self._get_fuel()
        oxidizer = self._get_oxidizer()

        return cea_service.create_cea_service(
            oxidizer_name=cea_service.normalize_custom_propellant_name(oxidizer.name),
            oxidizer_card_string=cea_service.generate_card_string(
                [oxidizer.to_cea_dict(weight_percent=_REACTANT_WEIGHT_PERCENT)],
                reactant_type="oxid",
            ),
            fuel_name=cea_service.normalize_custom_propellant_name(fuel.name),
            fuel_card_string=cea_service.generate_card_string(
                [fuel.to_cea_dict(weight_percent=_REACTANT_WEIGHT_PERCENT)],
                reactant_type="fuel",
            ),
            oxidizer_to_fuel_ratio=self.oxidizer_to_fuel_ratio,
            has_condensed_phase=self.has_condensed_phase,
        )

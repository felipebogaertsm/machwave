import dataclasses
import typing

from .. import components as propellant_components
from .. import properties as propellant_properties
from . import base as propellant_base

if typing.TYPE_CHECKING:
    import machwave.services.cea as cea_service

# each card holds a single reactant
_REACTANT_WEIGHT_PERCENT = 100.0  # [%]


class BiliquidPropellant(propellant_base.Propellant):
    """
    Biliquid propellant with separate oxidizer and fuel.

    CEA sees each component as a reactant built from its formula, enthalpy and
    initial temperature, the same as a solid propellant component.
    """

    mixture_type = propellant_base.MixtureType.BILIQUID

    # Oxidizer molar enthalpy is quantized to this width [J/mol] before evaluation.
    OXIDIZER_ENTHALPY_QUANTIZATION: float = 100.0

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
        self._propellant_by_oxidizer_enthalpy_change: dict[
            float, BiliquidPropellant
        ] = {}

    def evaluate(
        self,
        chamber_pressure: float,
        expansion_ratio: float = 8.0,
        mixture_ratio: float | None = None,
        *,
        oxidizer_enthalpy_change: float = 0.0,
    ) -> propellant_properties.ThermochemicalProperties:
        """
        Evaluate thermochemical properties at given conditions.

        `oxidizer_enthalpy_change` moves the enthalpy on the oxidizer card. It is
        quantized to `OXIDIZER_ENTHALPY_QUANTIZATION`, and each quantized change keeps
        its own CEA card and cache.

        Args:
            chamber_pressure: Chamber pressure [Pa].
            expansion_ratio: Nozzle area ratio (Ae/At).
            mixture_ratio: Ratio of the propellant mixture.
            oxidizer_enthalpy_change: Molar enthalpy of the oxidizer burned less the
                oxidizer component's [J/mol].

        Returns:
            ThermochemicalProperties.

        Raises:
            ValueError: If evaluation fails.
            MissingOptionalDependencyError: If the `cea` extra is not installed.
        """
        quantized_enthalpy_change = (
            round(oxidizer_enthalpy_change / self.OXIDIZER_ENTHALPY_QUANTIZATION)
            * self.OXIDIZER_ENTHALPY_QUANTIZATION
        )
        if quantized_enthalpy_change == 0.0:
            return super().evaluate(chamber_pressure, expansion_ratio, mixture_ratio)

        propellant = self._propellant_by_oxidizer_enthalpy_change.get(
            quantized_enthalpy_change
        )
        if propellant is None:
            oxidizer = self._get_oxidizer()
            propellant = BiliquidPropellant(
                name=self.name,
                components=[
                    dataclasses.replace(
                        oxidizer,
                        enthalpy=oxidizer.enthalpy + quantized_enthalpy_change,
                    ),
                    self._get_fuel(),
                ],
                oxidizer_to_fuel_ratio=self.oxidizer_to_fuel_ratio,
            )
            self._propellant_by_oxidizer_enthalpy_change[quantized_enthalpy_change] = (
                propellant
            )
        return propellant.evaluate(chamber_pressure, expansion_ratio, mixture_ratio)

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

        oxidizer = self._get_oxidizer()
        fuel = self._get_fuel()

        return cea_service.create_cea_service(
            oxidizer_name=cea_service.normalize_custom_propellant_name(oxidizer.name),
            oxidizer_card_string=_generate_reactant_card(
                oxidizer, cea_service.ReactantType.OXIDIZER
            ),
            fuel_name=cea_service.normalize_custom_propellant_name(fuel.name),
            fuel_card_string=_generate_reactant_card(
                fuel, cea_service.ReactantType.FUEL
            ),
            oxidizer_to_fuel_ratio=self.oxidizer_to_fuel_ratio,
            has_condensed_phase=self.has_condensed_phase,
        )


def _generate_reactant_card(
    component: propellant_components.PropellantComponent,
    reactant_type: "cea_service.ReactantType",
) -> str:
    import machwave.services.cea as cea_service

    return cea_service.generate_card_string(
        [component.to_cea_dict(weight_percent=_REACTANT_WEIGHT_PERCENT)],
        reactant_type=reactant_type,
    )

import dataclasses
import typing
from collections.abc import Mapping, Sequence

from .. import components as propellant_components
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

    # 200 J/kg on ethanol moves the flame temperature by about 0.02 K
    ENTHALPY_GAIN_QUANTIZATION: float = 200.0  # [J/kg]

    def __init__(
        self,
        name: str,
        components: Sequence[propellant_components.PropellantComponent] | None = None,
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
        self._heated_propellants: dict[
            tuple[tuple[propellant_components.ComponentRole, float], ...],
            BiliquidPropellant,
        ] = {}
        self._validate_components()

    def get_heated_propellant(
        self, enthalpy_gains: Mapping[propellant_components.ComponentRole, float]
    ) -> "BiliquidPropellant":
        """
        Return this propellant with components that gained enthalpy before injection.

        Gains are quantized to `ENTHALPY_GAIN_QUANTIZATION`, and the propellant built
        for each set of gains is kept with its evaluations. The combustion gas keeps the
        heat it loses to a cooled wall, so the flame temperature is an upper bound.

        Args:
            enthalpy_gains: Enthalpy gain [J/kg], keyed by component role. A role left
                out gains none. The gain of an additive is ignored, because the
                equilibrium leaves additives out.

        Returns:
            The heated propellant, or this one if every gain rounds to zero.

        Raises:
            ValueError: If the formula of a heated component has an element with no
                known atomic weight.
        """
        quantized_gains = {
            component.role: round(
                enthalpy_gains.get(component.role, 0.0)
                / self.ENTHALPY_GAIN_QUANTIZATION
            )
            * self.ENTHALPY_GAIN_QUANTIZATION
            for component in self.components
        }
        if not any(quantized_gains.values()):
            return self

        key = tuple(sorted(quantized_gains.items()))
        if key not in self._heated_propellants:
            heated_propellant = BiliquidPropellant(
                name=self.name,
                components=[
                    dataclasses.replace(
                        component,
                        enthalpy=component.enthalpy
                        + quantized_gains[component.role] * component.molar_mass,
                    )
                    if quantized_gains[component.role]
                    else component
                    for component in self.components
                ],
                oxidizer_to_fuel_ratio=self.oxidizer_to_fuel_ratio,
            )
            # each fallback warns once per propellant, heated or not
            heated_propellant._warned_fallbacks = self._warned_fallbacks
            self._heated_propellants[key] = heated_propellant
        return self._heated_propellants[key]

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

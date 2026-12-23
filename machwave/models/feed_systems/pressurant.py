"""Supplies of the inert gas that pressurizes a regulated tank."""

import abc
import dataclasses
import math
import typing

if typing.TYPE_CHECKING:
    import machwave.services.coolprop as coolprop_service


def _get_coolprop(pressurant_name: str) -> "coolprop_service.CoolPropService":
    """
    Return the property service of a pressurant.

    Raises:
        ValueError: If the pressurant is unknown to CoolProp.
    """
    import machwave.services.coolprop as coolprop_service

    coolprop = coolprop_service.CoolPropService(pressurant_name)
    try:
        coolprop.get_critical_temperature()
    except ValueError as error:
        raise ValueError(
            "pressurant_name must be a fluid recognized by CoolProp, got "
            f"{pressurant_name!r}"
        ) from error
    return coolprop


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class PressurantSupplyState:
    """
    The gas in a pressurant supply, or as it leaves a regulator on it.

    Attributes:
        pressure: Gas pressure [Pa]. Infinite for an unlimited supply.
        temperature: Gas temperature [K].
        density: Gas density [kg/m^3]. Infinite for an unlimited supply.
    """

    pressure: float
    temperature: float
    density: float


class PressurantSupply(abc.ABC):
    """
    Where a pressure regulator takes its gas from.

    A supply carries no state. The integrator owns the pressurant mass delivered and
    passes it in. Regulators given the same supply object draw from it together.

    Attributes:
        pressurant_name: Name of the pressurant in the CoolProp database.
        initial_state: State of the supply before it delivers any gas.
    """

    pressurant_name: str
    initial_state: PressurantSupplyState
    _coolprop: "coolprop_service.CoolPropService"

    @abc.abstractmethod
    def get_state(self, mass_delivered: float) -> PressurantSupplyState:
        """
        Return the state of the gas left in the supply.

        Args:
            mass_delivered: Pressurant mass drawn from the supply so far [kg].

        Returns:
            Pressure, temperature and density of the gas.
        """

    @abc.abstractmethod
    def get_outlet_state(
        self, supply_state: PressurantSupplyState, *, outlet_pressure: float
    ) -> PressurantSupplyState:
        """
        Return the state of the gas after a regulator drops its pressure.

        Args:
            supply_state: State of the supply.
            outlet_pressure: Pressure at the regulator outlet [Pa], no more than the
                supply pressure.

        Returns:
            Pressure, temperature and density of the gas.
        """

    def get_density(self, *, temperature: float, pressure: float) -> float:
        """Return the pressurant density at a temperature [K] and pressure [Pa]."""
        return self._coolprop.get_density_at_temperature_pressure(
            float(temperature), float(pressure)
        )

    def get_speed_of_sound(self, *, density: float, pressure: float) -> float:
        """Return the speed of sound at a density [kg/m^3] and pressure [Pa]."""
        return self._coolprop.get_speed_of_sound_at_density_pressure(
            float(density), float(pressure)
        )

    def is_gas(self, *, temperature: float, pressure: float) -> bool:
        """Return whether the pressurant is a gas, with no liquid in it."""
        if temperature >= self._coolprop.get_critical_temperature():
            return True
        return pressure < self._coolprop.get_saturation_pressure(float(temperature))


@dataclasses.dataclass(frozen=True, kw_only=True)
class UnlimitedPressurantSupply(PressurantSupply):
    """
    Supply that never runs out and never cools.

    Attributes:
        pressurant_name: Name of the pressurant in the CoolProp database.
        delivery_temperature: Temperature the pressurant is delivered at [K].
        initial_state: State of the supply, which never changes.
    """

    pressurant_name: str
    delivery_temperature: float
    initial_state: PressurantSupplyState = dataclasses.field(
        init=False, repr=False, compare=False
    )
    _coolprop: "coolprop_service.CoolPropService" = dataclasses.field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.delivery_temperature <= 0.0:
            raise ValueError(
                "delivery_temperature must be strictly positive, got "
                f"{self.delivery_temperature}"
            )
        object.__setattr__(self, "_coolprop", _get_coolprop(self.pressurant_name))
        object.__setattr__(
            self,
            "initial_state",
            PressurantSupplyState(
                pressure=math.inf,
                temperature=float(self.delivery_temperature),
                density=math.inf,
            ),
        )

    def get_state(self, mass_delivered: float) -> PressurantSupplyState:
        """
        Return the state of the supply, the same at any mass delivered.

        Args:
            mass_delivered: Pressurant mass drawn from the supply so far [kg]. Unused.

        Returns:
            The initial state.
        """
        return self.initial_state

    def get_outlet_state(
        self, supply_state: PressurantSupplyState, *, outlet_pressure: float
    ) -> PressurantSupplyState:
        """
        Return the gas at the outlet pressure and the delivery temperature.

        Args:
            supply_state: State of the supply.
            outlet_pressure: Pressure at the regulator outlet [Pa].

        Returns:
            Pressure, temperature and density of the gas.
        """
        return PressurantSupplyState(
            pressure=outlet_pressure,
            temperature=supply_state.temperature,
            density=self.get_density(
                temperature=supply_state.temperature, pressure=outlet_pressure
            ),
        )


@dataclasses.dataclass(frozen=True, kw_only=True)
class PressurantTank(PressurantSupply):
    """
    High-pressure tank of inert gas that supplies the regulators.

    It stores only pressurant and never propellant, which sits in a `RegulatedTank`.
    Its gas expands at constant entropy as it empties, and at constant enthalpy across
    a regulator. Also called a pressurant bottle.

    No heat crosses its wall, and the gas must not condense.

    Attributes:
        pressurant_name: Name of the pressurant in the CoolProp database.
        volume: Internal volume [m^3].
        initial_pressure: Pressure of the gas as loaded [Pa].
        initial_temperature: Temperature of the gas as loaded [K].
        initial_state: State of the gas as loaded.
        loaded_mass: Pressurant mass as loaded [kg].

    References:
        Cengel, Y. A., & Boles, M. A. (2015). Thermodynamics: An Engineering
        Approach, 8th ed., Ch. 7, and Ch. 5 and 12 for the throttling.
    """

    pressurant_name: str
    volume: float
    initial_pressure: float
    initial_temperature: float
    initial_state: PressurantSupplyState = dataclasses.field(
        init=False, repr=False, compare=False
    )
    loaded_mass: float = dataclasses.field(init=False, compare=False)
    _entropy: float = dataclasses.field(init=False, repr=False, compare=False)
    _coolprop: "coolprop_service.CoolPropService" = dataclasses.field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        for name in ("volume", "initial_pressure", "initial_temperature"):
            if getattr(self, name) <= 0.0:
                raise ValueError(
                    f"{name} must be strictly positive, got {getattr(self, name)}"
                )

        coolprop = _get_coolprop(self.pressurant_name)
        object.__setattr__(self, "_coolprop", coolprop)

        pressure = float(self.initial_pressure)
        temperature = float(self.initial_temperature)
        self._check_is_gas(temperature=temperature, pressure=pressure)
        density = coolprop.get_density_at_temperature_pressure(temperature, pressure)
        entropy = coolprop.get_entropy_at_temperature_pressure(temperature, pressure)
        object.__setattr__(self, "loaded_mass", density * float(self.volume))
        object.__setattr__(self, "_entropy", entropy)
        object.__setattr__(
            self,
            "initial_state",
            PressurantSupplyState(
                pressure=pressure, temperature=temperature, density=density
            ),
        )

    def _check_is_gas(self, *, temperature: float, pressure: float) -> None:
        if not self.is_gas(temperature=temperature, pressure=pressure):
            raise ValueError(
                f"{self.pressurant_name} condenses in the pressurant tank at "
                f"{temperature} K and {pressure} Pa; the model holds only for a gas"
            )

    def get_state(self, mass_delivered: float) -> PressurantSupplyState:
        """
        Return the state of the gas left in the pressurant tank.

        Args:
            mass_delivered: Pressurant mass drawn from the pressurant tank so far [kg].

        Returns:
            Pressure, temperature and density of the gas.

        Raises:
            ValueError: If the pressurant tank holds less than the mass delivered, or
                if the gas left in it condenses.
        """
        if mass_delivered >= self.loaded_mass:
            raise ValueError(
                f"the pressurant tank holds only {self.loaded_mass} kg of "
                f"{self.pressurant_name}, got a mass_delivered of {mass_delivered} kg"
            )
        density = (self.loaded_mass - mass_delivered) / float(self.volume)
        temperature, pressure = (
            self._coolprop.get_temperature_and_pressure_at_density_entropy(
                density, self._entropy
            )
        )
        self._check_is_gas(temperature=temperature, pressure=pressure)
        return PressurantSupplyState(
            pressure=pressure, temperature=temperature, density=density
        )

    def get_outlet_state(
        self, supply_state: PressurantSupplyState, *, outlet_pressure: float
    ) -> PressurantSupplyState:
        """
        Return the gas expanded to the outlet pressure at constant enthalpy.

        Args:
            supply_state: State of the gas in the pressurant tank.
            outlet_pressure: Pressure at the regulator outlet [Pa], no more than the
                supply pressure.

        Returns:
            Pressure, temperature and density of the gas.

        Raises:
            ValueError: If the gas condenses as it expands.
        """
        if outlet_pressure >= supply_state.pressure:
            return supply_state

        temperature, density = (
            self._coolprop.get_temperature_and_density_at_pressure_enthalpy(
                outlet_pressure,
                self._coolprop.get_enthalpy_at_temperature_pressure(
                    supply_state.temperature, supply_state.pressure
                ),
            )
        )
        # a flash on the dome returns the saturation pressure, so compare densities
        if (
            temperature < self._coolprop.get_critical_temperature()
            and density > self._coolprop.get_saturated_vapor_density(temperature)
        ):
            raise ValueError(
                f"{self.pressurant_name} condenses in the regulator as it expands from "
                f"{supply_state.temperature} K and {supply_state.pressure} Pa to "
                f"{outlet_pressure} Pa; the model holds only for a gas"
            )
        return PressurantSupplyState(
            pressure=outlet_pressure, temperature=temperature, density=density
        )

"""Propellant tank held at a set pressure by regulated inert gas."""

import dataclasses
import typing

import machwave.models.feed_systems.tank as tank_models

if typing.TYPE_CHECKING:
    import machwave.models.feed_systems.lines as line_models
    import machwave.services.coolprop as coolprop_service


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class IdealPressureRegulator:
    """
    Regulator that holds its setpoint at any flow, from a supply that never runs out.

    Attributes:
        setpoint_pressure: Pressure the regulator holds in the ullage [Pa].
        pressurant_name: Name of the pressurant in the CoolProp database.
        delivery_temperature: Temperature the pressurant reaches the ullage at, and
            stays at [K].

    References:
        NASA SP-8112 (1975). Pressurization Systems for Liquid Rockets.
    """

    setpoint_pressure: float
    pressurant_name: str
    delivery_temperature: float

    def __post_init__(self) -> None:
        import machwave.services.coolprop as coolprop_service

        if self.setpoint_pressure <= 0.0:
            raise ValueError(
                "setpoint_pressure must be strictly positive, got "
                f"{self.setpoint_pressure}"
            )
        if self.delivery_temperature <= 0.0:
            raise ValueError(
                "delivery_temperature must be strictly positive, got "
                f"{self.delivery_temperature}"
            )

        coolprop = coolprop_service.CoolPropService(self.pressurant_name)
        try:
            critical_temperature = coolprop.get_critical_temperature()
        except ValueError as error:
            raise ValueError(
                "pressurant_name must be a fluid recognized by CoolProp, got "
                f"{self.pressurant_name!r}"
            ) from error
        if self.delivery_temperature >= critical_temperature:
            return

        saturation_pressure = coolprop.get_saturation_pressure(
            self.delivery_temperature
        )
        if self.setpoint_pressure >= saturation_pressure:
            raise ValueError(
                f"{self.pressurant_name} at {self.delivery_temperature} K is a gas "
                f"only below its saturation pressure {saturation_pressure} Pa, got a "
                f"setpoint_pressure of {self.setpoint_pressure} Pa"
            )

    def get_pressurant_density(self) -> float:
        """Return the pressurant density in the ullage [kg/m^3]."""
        import machwave.services.coolprop as coolprop_service

        return coolprop_service.CoolPropService(
            self.pressurant_name
        ).get_density_at_temperature_pressure(
            self.delivery_temperature, self.setpoint_pressure
        )


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class _RegulatedFluids:
    """Fluid properties, with the inputs they were evaluated at."""

    inputs: tuple[float, float, float, str]
    temperature: float
    saturation_state: "coolprop_service.EquilibriumState"
    liquid_density: float
    pressurant_density: float


class RegulatedTank(tank_models.PropellantTank):
    """
    A tank of subcooled liquid held at the setpoint of a pressure regulator.

    Pressurant fills the volume the liquid leaves. The liquid stays at its loading
    temperature and does not evaporate into the ullage. The gas in the ullage before
    the liquid drains is not counted as delivered.

    References:
        NASA SP-8112 (1975). Pressurization Systems for Liquid Rockets.
    """

    isothermal = True

    def __init__(
        self,
        fluid_name: str,
        volume: float,
        temperature: float,
        initial_fluid_mass: float,
        regulator: IdealPressureRegulator,
    ) -> None:
        """
        Initialize a regulated tank.

        Args:
            fluid_name: Name of the propellant in the CoolProp database.
            volume: Internal volume of the tank [m^3] (>0).
            temperature: Temperature of the liquid [K], between its triple point and
                its critical point.
            initial_fluid_mass: Liquid mass the tank is loaded with [kg] (>=0).
            regulator: Regulator that holds the tank pressure. Its setpoint must be
                above the saturation pressure of the liquid.

        Raises:
            ValueError: If the fluid is unknown to CoolProp, if any argument is
                outside its valid range, or if the liquid does not fit the tank.
            MissingOptionalDependencyError: If the `liquid` extra is not installed.
        """
        import machwave.services.coolprop as coolprop_service

        self.fluid_name = fluid_name
        self.volume = volume
        self.temperature = temperature
        self.initial_fluid_mass = initial_fluid_mass
        self.regulator = regulator

        self._coolprop = coolprop_service.CoolPropService(fluid_name)
        self._fluids: _RegulatedFluids | None = None

        tank_models.validate_loading(
            volume=volume,
            temperature=temperature,
            initial_fluid_mass=initial_fluid_mass,
        )
        # checks the temperature, setpoint and fill
        self._get_fluids()

    def _get_fluids(self) -> _RegulatedFluids:
        """
        Return the fluid properties at the current temperature and regulator.

        They are rebuilt when either has changed, as when a Monte Carlo scenario
        samples it.
        """
        temperature = float(self.temperature)
        # copied out, since Monte Carlo sampling writes to the regulator in place
        inputs = (
            temperature,
            float(self.regulator.setpoint_pressure),
            float(self.regulator.delivery_temperature),
            self.regulator.pressurant_name,
        )
        if self._fluids is not None and self._fluids.inputs == inputs:
            return self._fluids

        tank_models.validate_two_phase_temperature(self._coolprop, temperature)
        setpoint_pressure = self.regulator.setpoint_pressure
        saturation_state = self._coolprop.get_saturation_state(temperature)
        if setpoint_pressure <= saturation_state.pressure:
            raise ValueError(
                f"setpoint_pressure {setpoint_pressure} Pa must be above the "
                f"saturation pressure of {self.fluid_name} at {temperature} K, "
                f"{saturation_state.pressure} Pa"
            )

        liquid_density = self._coolprop.get_density_at_temperature_pressure(
            temperature, setpoint_pressure
        )
        maximum_fluid_mass = liquid_density * self.volume
        if self.initial_fluid_mass > maximum_fluid_mass:
            raise ValueError(
                f"Tank overfilled: initial_fluid_mass {self.initial_fluid_mass} kg "
                f"exceeds the {maximum_fluid_mass} kg of {self.fluid_name} that fit "
                f"at {temperature} K and {setpoint_pressure} Pa"
            )

        self._fluids = _RegulatedFluids(
            inputs=inputs,
            temperature=temperature,
            saturation_state=saturation_state,
            liquid_density=liquid_density,
            pressurant_density=self.regulator.get_pressurant_density(),
        )
        return self._fluids

    @property
    def initial_internal_energy(self) -> float:
        """Internal energy of the liquid the tank is loaded with [J]."""
        fluids = self._get_fluids()
        return (
            self._coolprop.get_internal_energy_at_temperature_density(
                fluids.temperature, fluids.liquid_density
            )
            * self.initial_fluid_mass
        )

    def get_state(
        self, line_state: "line_models.LineState", *, volume: float | None = None
    ) -> tank_models.TankFluidState:
        """
        Resolve the liquid in the tank at a line state.

        Args:
            line_state: Fluid mass of the line. The internal energy is unused.
            volume: Volume of the liquid and the ullage [m^3]. None for the tank
                volume.

        Returns:
            The tank fluid state, at the setpoint pressure. An empty tank stays at
            the setpoint, with zero density and liquid mass.
        """
        fluids = self._get_fluids()
        has_liquid = line_state.fluid_mass > 0.0
        return tank_models.TankFluidState(
            fluid_mass=line_state.fluid_mass,
            volume=self.volume if volume is None else volume,
            temperature=fluids.temperature,
            pressure=float(self.regulator.setpoint_pressure),
            saturated_liquid_density=fluids.saturation_state.saturated_liquid_density,
            saturated_vapor_density=fluids.saturation_state.saturated_vapor_density,
            density=fluids.liquid_density if has_liquid else 0.0,
            liquid_mass=line_state.fluid_mass,
            is_delivering_liquid=has_liquid,
        )

    def get_outflow_specific_enthalpy(
        self, tank_state: tank_models.TankFluidState, *, mass_drained: float
    ) -> float:
        """
        Return the specific enthalpy of the liquid leaving the tank [J/kg].

        Args:
            tank_state: State of the tank at the start of the step, from
                `get_state`.
            mass_drained: Mass leaving the tank over the step [kg]. Unused.

        Returns:
            Specific enthalpy of the leaving liquid [J/kg], zero for an empty tank.
        """
        if tank_state.fluid_mass <= 0.0:
            return 0.0
        return self._coolprop.get_enthalpy_at_temperature_pressure(
            tank_state.temperature, tank_state.pressure
        )

    def get_pressurant_mass_delivered(self, mass_drained: float) -> float:
        """
        Return the pressurant that fills the volume of the drained liquid [kg].

        Args:
            mass_drained: Liquid mass drained from the tank [kg].

        Returns:
            Pressurant mass that enters the ullage [kg].
        """
        fluids = self._get_fluids()
        return mass_drained * fluids.pressurant_density / fluids.liquid_density

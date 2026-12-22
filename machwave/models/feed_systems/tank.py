import abc
import dataclasses
import typing
import warnings

if typing.TYPE_CHECKING:
    import machwave.models.feed_systems.lines as line_models
    import machwave.services.coolprop as coolprop_service

DEPRECATED_QUERY_REMOVAL_VERSION = "0.12.0"


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class TankFluidState:
    """
    The fluid in a tank at one line state and volume.

    Attributes:
        fluid_mass: Total mass of fluid in the tank [kg].
        volume: Volume the fluid fills [m^3].
        temperature: Fluid temperature [K].
        pressure: Tank pressure [Pa]. Zero for an empty self-pressurized tank.
        saturated_liquid_density: Saturated liquid density at the temperature
            [kg/m^3].
        saturated_vapor_density: Saturated vapor density at the temperature
            [kg/m^3].
        density: Density of the fluid the tank delivers [kg/m^3]. In a
            self-pressurized tank, the saturated liquid while liquid remains and the
            bulk density once vapor alone does. In a regulated tank, the liquid at
            the setpoint pressure.
        liquid_mass: Mass of liquid in the tank [kg].
        is_delivering_liquid: Whether the tank still holds liquid to feed, which
            is while the fluid mass exceeds the saturated vapor that fills it.
    """

    fluid_mass: float
    volume: float
    temperature: float
    pressure: float
    saturated_liquid_density: float
    saturated_vapor_density: float
    density: float
    liquid_mass: float
    is_delivering_liquid: bool

    @property
    def vapor_density(self) -> float:
        """Vapor density [kg/m^3]. Saturated while liquid remains, bulk after."""
        if self.is_delivering_liquid:
            return self.saturated_vapor_density
        return self.density


def validate_loading(
    *, volume: float, temperature: float, initial_fluid_mass: float
) -> None:
    """
    Validate what a tank is loaded with.

    Args:
        volume: Internal volume of the tank [m^3].
        temperature: Loading temperature [K].
        initial_fluid_mass: Loaded fluid mass [kg].

    Raises:
        ValueError: If the volume or the temperature is not strictly positive, or if
            the mass is negative.
    """
    if volume <= 0.0:
        raise ValueError(f"volume must be strictly positive, got {volume}")
    if temperature <= 0.0:
        raise ValueError(f"temperature must be strictly positive, got {temperature}")
    if initial_fluid_mass < 0.0:
        raise ValueError(
            f"initial_fluid_mass must be non-negative, got {initial_fluid_mass}"
        )


def validate_two_phase_temperature(
    coolprop: "coolprop_service.CoolPropService", temperature: float
) -> None:
    """
    Validate a temperature against the two-phase range of a fluid.

    The range spans the triple point up to, but not including, the critical
    temperature. At and above the critical point the liquid and vapor phases
    are no longer distinct, so the saturation model does not hold.

    Args:
        coolprop: Property service of the fluid.
        temperature: Temperature to check [K].

    Raises:
        ValueError: If the fluid is unknown to CoolProp, or if the
            temperature lies outside the two-phase range of the fluid.
    """
    try:
        triple_point_temperature = coolprop.get_triple_point_temperature()
        critical_temperature = coolprop.get_critical_temperature()
    except ValueError as error:
        raise ValueError(
            "fluid_name must be a fluid recognized by CoolProp, got "
            f"{coolprop.fluid_name!r}"
        ) from error

    if not triple_point_temperature <= temperature < critical_temperature:
        raise ValueError(
            f"temperature {temperature} K is outside the two-phase range "
            f"of {coolprop.fluid_name}, which spans {triple_point_temperature} K "
            f"(triple point) up to but excluding {critical_temperature} K "
            f"(critical point)"
        )


class PropellantTank(abc.ABC):
    """
    What a propellant line, a feed system and the simulation need from a tank.

    A tank carries no propellant state. The integrator owns it and passes it in as a
    line state.

    Attributes:
        fluid_name: Name of the propellant in the CoolProp database.
        volume: Internal volume of the tank [m^3].
        temperature: Temperature the tank is loaded at [K].
        initial_fluid_mass: Propellant mass the tank is loaded with [kg].
        isothermal: Whether the temperature is held where the tank was loaded. If
            not, the integrator carries the internal energy beside the mass.
    """

    fluid_name: str
    volume: float
    temperature: float
    initial_fluid_mass: float
    isothermal: bool

    @property
    @abc.abstractmethod
    def initial_internal_energy(self) -> float:
        """Internal energy of the propellant the tank is loaded with [J]."""

    @abc.abstractmethod
    def get_state(
        self, line_state: "line_models.LineState", *, volume: float | None = None
    ) -> TankFluidState:
        """
        Resolve the fluid in the tank at a line state.

        Args:
            line_state: Fluid mass and internal energy of the line.
            volume: Volume the fluid fills [m^3]. None for the tank volume.

        Returns:
            The tank fluid state.
        """

    @abc.abstractmethod
    def get_outflow_specific_enthalpy(
        self, tank_state: TankFluidState, *, mass_drained: float
    ) -> float:
        """
        Return the specific enthalpy of the fluid leaving the tank [J/kg].

        Args:
            tank_state: State of the tank at the start of the step, from
                `get_state`.
            mass_drained: Mass leaving the tank over the step [kg].

        Returns:
            Specific enthalpy of the leaving fluid [J/kg].
        """

    @abc.abstractmethod
    def get_pressurant_mass_delivered(self, mass_drained: float) -> float:
        """
        Return the pressurant that enters the tank as propellant drains [kg].

        Args:
            mass_drained: Propellant mass drained from the tank [kg].

        Returns:
            Pressurant mass [kg]. Zero for a self-pressurized tank.
        """


class _ThermalModel(abc.ABC):
    """
    How the tank temperature follows its fluid.

    Holds the saturation state at the loaded temperature, computed once.
    """

    def __init__(
        self,
        coolprop: "coolprop_service.CoolPropService",
        *,
        fluid_name: str,
        loaded_temperature: float,
    ) -> None:
        self.coolprop = coolprop
        self.fluid_name = fluid_name
        self.loaded_temperature = loaded_temperature
        self.loaded_saturation_state = coolprop.get_saturation_state(loaded_temperature)

    @abc.abstractmethod
    def get_equilibrium_state(
        self, fluid_mass: float, internal_energy: float | None, volume: float
    ) -> "coolprop_service.EquilibriumState":
        """
        Return the equilibrium state of a non-empty tank.

        Args:
            fluid_mass: Total mass of fluid in the tank [kg] (>0).
            internal_energy: Internal energy of that fluid [J].
            volume: Volume the fluid fills [m^3].
        """


class _IsothermalModel(_ThermalModel):
    """Temperature held where the tank was loaded."""

    def get_equilibrium_state(
        self, fluid_mass: float, internal_energy: float | None, volume: float
    ) -> "coolprop_service.EquilibriumState":
        saturation_state = self.loaded_saturation_state
        if fluid_mass > saturation_state.saturated_vapor_density * volume:
            return saturation_state

        return dataclasses.replace(
            saturation_state,
            pressure=self.coolprop.get_pressure_at_temperature_density(
                self.loaded_temperature, fluid_mass / volume
            ),
        )


class _EnergyBalanceModel(_ThermalModel):
    """
    Temperature fixed by the fluid mass and internal energy.

    The bulk density and the specific internal energy fix the state, and the
    temperature that comes out of it fixes the saturation densities.
    """

    def get_equilibrium_state(
        self, fluid_mass: float, internal_energy: float | None, volume: float
    ) -> "coolprop_service.EquilibriumState":
        if internal_energy is None:
            raise ValueError(
                "A tank running an energy balance needs the internal energy of "
                "its fluid alongside the mass; it starts at "
                "initial_internal_energy."
            )

        density = fluid_mass / volume
        specific_internal_energy = internal_energy / fluid_mass
        try:
            return self.coolprop.get_equilibrium_state(
                density, specific_internal_energy
            )
        except ValueError as error:
            raise ValueError(
                f"{self.fluid_name} at {density:.3f} kg/m^3 and "
                f"{specific_internal_energy:.1f} J/kg is outside the range "
                "CoolProp holds it over; the tank has drained or cooled past "
                "what the two-phase model covers."
            ) from error


class Tank(PropellantTank):
    """
    A generic two-phase tank model for any single fluid recognized by CoolProp.

    This is a static description of the tank: it carries no propellant state.
    `get_state` resolves the fluid at the line state passed in by the caller,
    which lets the integrator own that state and keeps the model re-runnable.

    By default the tank runs an energy balance. Its state is the fluid mass and the
    internal energy the integrator carries beside it. The saturation pressure falls
    as the tank cools over the burn. Liquid and vapor share one temperature.

    An isothermal tank is a pure function of the fluid mass. Its temperature is
    held where it was loaded, so a self-pressurizing tank holds its saturation
    pressure flat for as long as any liquid remains.

    Assumptions:
      - Two-phase equilibrium if there's enough mass to form liquid + vapor.
      - If insufficient mass for liquid, treat it as single-phase vapor via
        the real-gas equation of state.
      - No heat crosses the tank wall. For a moving boundary, such as a piston,
        the cycle passes the volume the fluid fills and the simulation takes
        out the boundary work.

    References:
        Zimmerman, J. E., Waxman, B. S., Cantwell, B. J., & Zilliac, G. G. (2013).
        Review and Evaluation of Models for Self-Pressurizing Propellant Tank
        Dynamics. AIAA 2013-4045, Eqs. 20-23, without wall heat transfer.
    """

    def __init__(
        self,
        fluid_name: str,
        volume: float,
        temperature: float,
        initial_fluid_mass: float,
        overfill_tolerance: float = 0.01,
        isothermal: bool = False,
    ) -> None:
        """
        Initialize a two-phase tank model.

        Args:
            fluid_name: Name of the fluid in the CoolProp database.
            volume: Internal volume of the tank [m^3] (>0).
            temperature: Absolute temperature [K] the tank is loaded at (>0).
                An isothermal tank stays there; a tank running an energy
                balance starts there and cools from it.
            initial_fluid_mass: Initial total mass of fluid [kg] (>=0). This is
                the tank's loading; the integrator owns the mass thereafter.
            overfill_tolerance: Allowed fraction over the saturated liquid
                density, e.g. 0.01 = 1% (>=0).
            isothermal: Whether the temperature is held where the tank was
                loaded. False (the default) runs an energy balance. Every query
                then needs the internal energy, which starts at
                `initial_internal_energy`.

        Raises:
            ValueError: If the fluid is unknown to CoolProp, if any argument is
                outside its valid physical range, or if the initial fill is
                denser than the saturated liquid.
            MissingOptionalDependencyError: If the `liquid` extra is not installed.
        """
        import machwave.services.coolprop as coolprop_service

        self.fluid_name = fluid_name
        self.volume = volume
        self.temperature = temperature
        self.initial_fluid_mass = initial_fluid_mass
        self.overfill_tolerance = overfill_tolerance
        self.isothermal = isothermal

        self._coolprop = coolprop_service.CoolPropService(fluid_name)

        self._validate()

        self._thermal_model: _ThermalModel | None = None
        # checks the loaded temperature and fill
        self._get_thermal_model()

    def _validate(self) -> None:
        """
        Validate the scalar tank inputs.

        Raises:
            ValueError: If any field is outside its valid physical range.
        """
        validate_loading(
            volume=self.volume,
            temperature=self.temperature,
            initial_fluid_mass=self.initial_fluid_mass,
        )
        if self.overfill_tolerance < 0.0:
            raise ValueError(
                "overfill_tolerance must be non-negative, got "
                f"{self.overfill_tolerance}"
            )

    def _check_not_overfilled(self, saturated_liquid_density: float) -> None:
        """
        Check whether the tank is overfilled within the `overfill_tolerance` threshold.

        Args:
            saturated_liquid_density: Saturated liquid density at the tank
                temperature [kg/m^3].

        Raises:
            ValueError: If the bulk density exceeds the saturated liquid density.
        """
        bulk_density = self.initial_fluid_mass / self.volume

        if bulk_density > saturated_liquid_density * (1 + self.overfill_tolerance):
            raise ValueError(
                f"Tank overfilled: bulk density {bulk_density:.1f} kg/m^3 exceeds "
                f"liquid density {saturated_liquid_density:.1f} kg/m^3 for "
                f"{self.fluid_name} at {self.temperature} K"
            )

    def _get_thermal_model(self) -> _ThermalModel:
        """
        Return the thermal model at the current tank temperature.

        The model is rebuilt when the temperature or the `isothermal` flag has
        changed since it was built, as when a Monte Carlo scenario samples it.

        Raises:
            ValueError: If the temperature lies outside the two-phase range of
                the fluid, or if the loading is denser than the saturated liquid
                at that temperature.
        """
        temperature = float(self.temperature)
        model_type = _IsothermalModel if self.isothermal else _EnergyBalanceModel
        thermal_model = self._thermal_model
        if (
            thermal_model is not None
            and type(thermal_model) is model_type
            and thermal_model.loaded_temperature == temperature
        ):
            return thermal_model

        validate_two_phase_temperature(self._coolprop, temperature)
        thermal_model = model_type(
            self._coolprop, fluid_name=self.fluid_name, loaded_temperature=temperature
        )
        self._check_not_overfilled(
            thermal_model.loaded_saturation_state.saturated_liquid_density
        )
        self._thermal_model = thermal_model
        return thermal_model

    @property
    def saturation_pressure(self) -> float:
        """Saturation pressure at the tank temperature [Pa]."""
        return self._get_thermal_model().loaded_saturation_state.pressure

    @property
    def saturated_liquid_density(self) -> float:
        """Saturated liquid density at the tank temperature [kg/m^3]."""
        return (
            self._get_thermal_model().loaded_saturation_state.saturated_liquid_density
        )

    @property
    def saturated_vapor_density(self) -> float:
        """Saturated vapor density at the tank temperature [kg/m^3]."""
        return self._get_thermal_model().loaded_saturation_state.saturated_vapor_density

    @property
    def initial_internal_energy(self) -> float:
        """
        Internal energy of the fluid the tank is loaded with [J].

        Where a tank running an energy balance starts. The integrator carries
        it from here, taking out the enthalpy of whatever leaves.
        """
        if self.initial_fluid_mass <= 0.0:
            return 0.0

        temperature = self._get_thermal_model().loaded_temperature
        return (
            self._coolprop.get_internal_energy_at_temperature_density(
                temperature, self.initial_fluid_mass / self.volume
            )
            * self.initial_fluid_mass
        )

    def _get_volume(self, volume: float | None) -> float:
        """
        Return the volume the fluid fills [m^3], the tank's own by default.

        Raises:
            ValueError: If the volume given is not strictly positive.
        """
        if volume is None:
            return self.volume
        if volume <= 0.0:
            raise ValueError(f"volume must be strictly positive, got {volume}")
        return volume

    def get_state(
        self, line_state: "line_models.LineState", *, volume: float | None = None
    ) -> TankFluidState:
        """
        Resolve the fluid in the tank at a line state.

        The pressure is the saturation pressure while liquid remains. Once vapor
        alone remains, it follows the real-gas equation of state at the bulk
        density, which keeps it continuous at the phase boundary.

        Args:
            line_state: Fluid mass and internal energy of the line. The internal
                energy is required for a tank running an energy balance and
                unused otherwise.
            volume: Volume the fluid fills [m^3]. None for the tank volume.

        Returns:
            The tank fluid state. An empty tank sits at the loaded temperature
            with zero pressure, density and liquid mass.

        Raises:
            ValueError: If a non-empty tank is given a volume that is not strictly
                positive, if a tank running an energy balance has no internal
                energy, or if its fluid has left the range CoolProp holds it over.
        """
        return self._resolve_state(
            line_state.fluid_mass, line_state.internal_energy, volume
        )

    def _resolve_state(
        self, fluid_mass: float, internal_energy: float | None, volume: float | None
    ) -> TankFluidState:
        thermal_model = self._get_thermal_model()
        if fluid_mass <= 0.0:
            # a drained tank below a piston fills no volume at all
            volume = self.volume if volume is None else volume
            loaded_saturation_state = thermal_model.loaded_saturation_state
            return TankFluidState(
                fluid_mass=fluid_mass,
                volume=volume,
                temperature=thermal_model.loaded_temperature,
                pressure=0.0,
                saturated_liquid_density=(
                    loaded_saturation_state.saturated_liquid_density
                ),
                saturated_vapor_density=loaded_saturation_state.saturated_vapor_density,
                density=0.0,
                liquid_mass=0.0,
                is_delivering_liquid=False,
            )

        volume = self._get_volume(volume)
        equilibrium_state = thermal_model.get_equilibrium_state(
            fluid_mass, internal_energy, volume
        )
        liquid_density = equilibrium_state.saturated_liquid_density
        vapor_density = equilibrium_state.saturated_vapor_density
        is_delivering_liquid = fluid_mass > vapor_density * volume
        if is_delivering_liquid:
            density = liquid_density
            liquid_mass = (fluid_mass - vapor_density * volume) / (
                1.0 - vapor_density / liquid_density
            )
        else:
            density = fluid_mass / volume
            liquid_mass = 0.0

        return TankFluidState(
            fluid_mass=fluid_mass,
            volume=volume,
            temperature=equilibrium_state.temperature,
            pressure=equilibrium_state.pressure,
            saturated_liquid_density=liquid_density,
            saturated_vapor_density=vapor_density,
            density=density,
            liquid_mass=liquid_mass,
            is_delivering_liquid=is_delivering_liquid,
        )

    def get_outflow_specific_enthalpy(
        self, tank_state: TankFluidState, *, mass_drained: float
    ) -> float:
        """
        Return the specific enthalpy of the fluid leaving the tank [J/kg].

        What the energy balance takes out per unit mass drained. The feed
        system draws liquid from the bottom while any remains, and vapor at the
        bulk state once none does, so this steps up by the latent heat as the
        last of the liquid goes. A draw larger than the liquid left takes
        saturated vapor for the rest.

        Args:
            tank_state: State of the tank at the start of the step, from
                `get_state`.
            mass_drained: Mass leaving the tank over the step [kg].

        Returns:
            Specific enthalpy of the leaving fluid [J/kg], zero for an empty tank.
        """
        if tank_state.fluid_mass <= 0:
            return 0.0

        temperature = tank_state.temperature
        if not tank_state.is_delivering_liquid:
            return self._coolprop.get_enthalpy_at_temperature_density(
                temperature, tank_state.density
            )

        liquid_enthalpy = self._coolprop.get_saturated_liquid_enthalpy(temperature)
        if mass_drained <= tank_state.liquid_mass:
            return liquid_enthalpy

        vapor_enthalpy = self._coolprop.get_saturated_vapor_enthalpy(temperature)
        liquid_fraction = tank_state.liquid_mass / mass_drained
        return vapor_enthalpy + liquid_fraction * (liquid_enthalpy - vapor_enthalpy)

    def get_pressurant_mass_delivered(self, mass_drained: float) -> float:
        """Return zero, since the tank pressurizes itself [kg]."""
        return 0.0

    def _get_deprecated_query_state(
        self,
        query_name: str,
        attribute_name: str,
        fluid_mass: float,
        internal_energy: float | None,
        volume: float | None,
    ) -> TankFluidState:
        warnings.warn(
            f"Tank.{query_name} is deprecated and will be removed in "
            f"{DEPRECATED_QUERY_REMOVAL_VERSION}; use "
            f"Tank.get_state(line_state).{attribute_name} instead.",
            DeprecationWarning,
            stacklevel=3,
        )
        return self._resolve_state(fluid_mass, internal_energy, volume)

    def get_temperature(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return the fluid temperature [K].

        Deprecated: use `get_state(line_state).temperature`.
        """
        return self._get_deprecated_query_state(
            "get_temperature", "temperature", fluid_mass, internal_energy, volume
        ).temperature

    def is_delivering_liquid(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> bool:
        """
        Whether the tank still holds liquid to feed, rather than vapor alone.

        Deprecated: use `get_state(line_state).is_delivering_liquid`.
        """
        return self._get_deprecated_query_state(
            "is_delivering_liquid",
            "is_delivering_liquid",
            fluid_mass,
            internal_energy,
            volume,
        ).is_delivering_liquid

    def get_pressure(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return the tank pressure [Pa].

        Deprecated: use `get_state(line_state).pressure`.
        """
        return self._get_deprecated_query_state(
            "get_pressure", "pressure", fluid_mass, internal_energy, volume
        ).pressure

    def get_liquid_mass(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return the mass of liquid in the tank [kg].

        Deprecated: use `get_state(line_state).liquid_mass`.
        """
        return self._get_deprecated_query_state(
            "get_liquid_mass", "liquid_mass", fluid_mass, internal_energy, volume
        ).liquid_mass

    def get_vapor_density(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return the density of the vapor in the tank [kg/m^3].

        Deprecated: use `get_state(line_state).vapor_density`.
        """
        return self._get_deprecated_query_state(
            "get_vapor_density", "vapor_density", fluid_mass, internal_energy, volume
        ).vapor_density

    def get_density(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return the density of the fluid the tank delivers [kg/m^3].

        Deprecated: use `get_state(line_state).density`.
        """
        return self._get_deprecated_query_state(
            "get_density", "density", fluid_mass, internal_energy, volume
        ).density

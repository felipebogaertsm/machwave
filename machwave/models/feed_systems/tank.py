import typing

if typing.TYPE_CHECKING:
    import machwave.services.coolprop as coolprop_service


class Tank:
    """
    A generic two-phase tank model for any single fluid recognized by CoolProp.

    This is a static description of the tank: it carries no propellant state.
    Pressure and density are pure functions of the state passed in by the
    caller, which lets the integrator own that state and keeps the model
    re-runnable.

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

        self._saturation_state_by_temperature: dict[
            float, coolprop_service.EquilibriumState
        ] = {}
        self._initial_internal_energy_by_temperature: dict[float, float] = {}
        self._pressure_by_mass_volume_temperature: dict[
            tuple[float, float, float], float
        ] = {}
        self._fluid_state_by_mass_energy_volume: dict[
            tuple[float, float, float], coolprop_service.EquilibriumState
        ] = {}

        # checks the loaded temperature and fill
        self._get_saturation_state()

    def _validate(self) -> None:
        """
        Validate the scalar tank inputs.

        Raises:
            ValueError: If any field is outside its valid physical range.
        """
        if self.volume <= 0.0:
            raise ValueError(f"volume must be strictly positive, got {self.volume}")
        if self.temperature <= 0.0:
            raise ValueError(
                f"temperature must be strictly positive, got {self.temperature}"
            )
        if self.initial_fluid_mass < 0.0:
            raise ValueError(
                "initial_fluid_mass must be non-negative, got "
                f"{self.initial_fluid_mass}"
            )
        if self.overfill_tolerance < 0.0:
            raise ValueError(
                "overfill_tolerance must be non-negative, got "
                f"{self.overfill_tolerance}"
            )

    def _validate_temperature_range(self) -> None:
        """
        Validate the temperature against the two-phase range of the fluid.

        The range spans the triple point up to, but not including, the critical
        temperature: at and above the critical point the liquid and vapor phases
        are no longer distinct, so the saturation model does not hold.

        Raises:
            ValueError: If the fluid is unknown to CoolProp, or if the
                temperature lies outside the two-phase range of the fluid.
        """
        try:
            triple_point_temperature = self._coolprop.get_triple_point_temperature()
            critical_temperature = self._coolprop.get_critical_temperature()
        except ValueError as error:
            raise ValueError(
                "fluid_name must be a fluid recognized by CoolProp, got "
                f"{self.fluid_name!r}"
            ) from error

        if not triple_point_temperature <= self.temperature < critical_temperature:
            raise ValueError(
                f"temperature {self.temperature} K is outside the two-phase range "
                f"of {self.fluid_name}, which spans {triple_point_temperature} K "
                f"(triple point) up to but excluding {critical_temperature} K "
                f"(critical point)"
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

    @property
    def _temperature_key(self) -> float:
        """Tank temperature as a hashable float [K]."""
        return float(self.temperature)

    def _get_saturation_state(self) -> "coolprop_service.EquilibriumState":
        """
        Return the saturation state at the tank temperature, memoized by it.

        Each new temperature is checked against the two-phase range and the
        loading before its state is kept.

        Raises:
            ValueError: If the temperature lies outside the two-phase range of
                the fluid, or if the loading is denser than the saturated liquid
                at that temperature.
        """
        temperature = self._temperature_key
        saturation_state = self._saturation_state_by_temperature.get(temperature)
        if saturation_state is not None:
            return saturation_state

        self._validate_temperature_range()
        saturation_state = self._coolprop.get_saturation_state(temperature)
        self._check_not_overfilled(saturation_state.saturated_liquid_density)

        self._saturation_state_by_temperature[temperature] = saturation_state
        return saturation_state

    @property
    def saturation_pressure(self) -> float:
        """Saturation pressure at the tank temperature [Pa]."""
        return self._get_saturation_state().pressure

    @property
    def saturated_liquid_density(self) -> float:
        """Saturated liquid density at the tank temperature [kg/m^3]."""
        return self._get_saturation_state().saturated_liquid_density

    @property
    def saturated_vapor_density(self) -> float:
        """Saturated vapor density at the tank temperature [kg/m^3]."""
        return self._get_saturation_state().saturated_vapor_density

    @property
    def initial_internal_energy(self) -> float:
        """
        Internal energy of the fluid the tank is loaded with [J].

        Where a tank running an energy balance starts. The integrator carries
        it from here, taking out the enthalpy of whatever leaves.
        """
        if self.initial_fluid_mass <= 0.0:
            return 0.0

        temperature = self._temperature_key
        initial_internal_energy = self._initial_internal_energy_by_temperature.get(
            temperature
        )
        if initial_internal_energy is not None:
            return initial_internal_energy

        initial_internal_energy = (
            self._coolprop.get_internal_energy_at_temperature_density(
                temperature, self.initial_fluid_mass / self.volume
            )
            * self.initial_fluid_mass
        )
        self._initial_internal_energy_by_temperature[temperature] = (
            initial_internal_energy
        )
        return initial_internal_energy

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

    def _get_fluid_state(
        self, fluid_mass: float, internal_energy: float | None, volume: float
    ) -> "coolprop_service.EquilibriumState":
        """
        Resolve the fluid at a mass, internal energy and volume, memoized.

        The bulk density and the specific internal energy fix the state, and
        the temperature that comes out of it fixes the saturation densities the
        fill state is read against.

        Raises:
            ValueError: If no internal energy was given, or if the fluid has
                left the range CoolProp holds it over.
        """
        if internal_energy is None:
            raise ValueError(
                "A tank running an energy balance needs the internal energy of "
                "its fluid alongside the mass; it starts at "
                "initial_internal_energy."
            )

        memo_key = (fluid_mass, internal_energy, volume)
        fluid_state = self._fluid_state_by_mass_energy_volume.get(memo_key)
        if fluid_state is not None:
            return fluid_state

        density = fluid_mass / volume
        specific_internal_energy = internal_energy / fluid_mass
        try:
            fluid_state = self._coolprop.get_equilibrium_state(
                density, specific_internal_energy
            )
        except ValueError as error:
            raise ValueError(
                f"{self.fluid_name} at {density:.3f} kg/m^3 and "
                f"{specific_internal_energy:.1f} J/kg is outside the range "
                "CoolProp holds it over; the tank has drained or cooled past "
                "what the two-phase model covers."
            ) from error

        self._fluid_state_by_mass_energy_volume[memo_key] = fluid_state
        return fluid_state

    def get_temperature(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return the fluid temperature [K].

        An isothermal tank stays where it was loaded. A tank running an energy
        balance follows its fluid down as the fluid boils to refill the ullage.

        Args:
            fluid_mass: Current total mass of fluid in the tank [kg].
            internal_energy: Current internal energy of that fluid [J].
                Required for a tank running an energy balance, unused
                otherwise.
            volume: Volume the fluid fills [m^3]. None for the tank volume.

        Returns:
            Fluid temperature [K].
        """
        if self.isothermal or fluid_mass <= 0:
            return self.temperature

        return self._get_fluid_state(
            fluid_mass, internal_energy, self._get_volume(volume)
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

        True while the fluid mass exceeds the mass of saturated vapor that
        fills the tank, which is where the two-phase equilibrium holds.

        Args:
            fluid_mass: Current total mass of fluid in the tank [kg].
            internal_energy: Current internal energy of that fluid [J].
                Required for a tank running an energy balance, unused
                otherwise.
            volume: Volume the fluid fills [m^3]. None for the tank volume.

        Returns:
            True if liquid remains in the tank.
        """
        volume = self._get_volume(volume)
        if self.isothermal:
            saturated_vapor_density = self.saturated_vapor_density
        else:
            saturated_vapor_density = self._get_fluid_state(
                fluid_mass, internal_energy, volume
            ).saturated_vapor_density

        return fluid_mass > saturated_vapor_density * volume

    def get_pressure(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return the tank pressure [Pa] for a given fluid state.

        1) An empty tank has zero pressure.
        2) If the fluid mass exceeds the mass of saturated vapor that fills the tank,
            the tank is partially liquid and the pressure is the saturation pressure.
        3) Otherwise, the tank is all sub-saturated vapor and the pressure follows the
            real-gas equation of state at the bulk density. This matches the saturation
            pressure at the phase boundary, so pressure stays continuous as the tank
            crosses out of the two-phase regime.

        A tank running an energy balance reads both off the state its mass and
        internal energy fix, which walks the saturation pressure down with the
        temperature instead of holding it flat.

        Args:
            fluid_mass: Current total mass of fluid in the tank [kg].
            internal_energy: Current internal energy of that fluid [J].
                Required for a tank running an energy balance, unused
                otherwise.
            volume: Volume the fluid fills [m^3]. None for the tank volume.

        Returns:
            Tank pressure [Pa].
        """
        if fluid_mass <= 0:
            return 0.0

        volume = self._get_volume(volume)
        if not self.isothermal:
            return self._get_fluid_state(fluid_mass, internal_energy, volume).pressure

        if self.is_delivering_liquid(fluid_mass, volume=volume):
            return self.saturation_pressure

        temperature = self._temperature_key
        memo_key = (fluid_mass, volume, temperature)
        pressure = self._pressure_by_mass_volume_temperature.get(memo_key)
        if pressure is not None:
            return pressure

        pressure = self._coolprop.get_pressure_at_temperature_density(
            temperature, fluid_mass / volume
        )
        self._pressure_by_mass_volume_temperature[memo_key] = pressure
        return pressure

    def get_liquid_mass(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return the mass of liquid in the tank [kg].

        Args:
            fluid_mass: Current total mass of fluid in the tank [kg].
            internal_energy: Current internal energy of that fluid [J].
                Required for a tank running an energy balance, unused
                otherwise.
            volume: Volume the fluid fills [m^3]. None for the tank volume.

        Returns:
            Liquid mass [kg], zero once the tank holds vapor alone.
        """
        volume = self._get_volume(volume)
        if fluid_mass <= 0 or not self.is_delivering_liquid(
            fluid_mass, internal_energy, volume=volume
        ):
            return 0.0

        if self.isothermal:
            liquid_density = self.saturated_liquid_density
            vapor_density = self.saturated_vapor_density
        else:
            fluid_state = self._get_fluid_state(fluid_mass, internal_energy, volume)
            liquid_density = fluid_state.saturated_liquid_density
            vapor_density = fluid_state.saturated_vapor_density

        return (fluid_mass - vapor_density * volume) / (
            1.0 - vapor_density / liquid_density
        )

    def get_vapor_density(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return the density of the vapor in the tank [kg/m^3].

        The saturated vapor in the ullage while liquid remains, the bulk density
        once the tank holds vapor alone.

        Args:
            fluid_mass: Current total mass of fluid in the tank [kg].
            internal_energy: Current internal energy of that fluid [J].
                Required for a tank running an energy balance, unused
                otherwise.
            volume: Volume the fluid fills [m^3]. None for the tank volume.

        Returns:
            Vapor density [kg/m^3], zero for an empty tank.
        """
        if fluid_mass <= 0:
            return 0.0

        volume = self._get_volume(volume)
        if not self.is_delivering_liquid(fluid_mass, internal_energy, volume=volume):
            return fluid_mass / volume

        if self.isothermal:
            return self.saturated_vapor_density
        return self._get_fluid_state(
            fluid_mass, internal_energy, volume
        ).saturated_vapor_density

    def get_outflow_specific_enthalpy(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        mass_drained: float,
        volume: float | None = None,
    ) -> float:
        """
        Return the specific enthalpy of the fluid leaving the tank [J/kg].

        What the energy balance takes out per unit mass drained. The feed
        system draws liquid from the bottom while any remains, and vapor at the
        bulk state once none does, so this steps up by the latent heat as the
        last of the liquid goes. A draw larger than the liquid left takes
        saturated vapor for the rest.

        Args:
            fluid_mass: Current total mass of fluid in the tank [kg].
            internal_energy: Current internal energy of that fluid [J].
                Required for a tank running an energy balance, unused
                otherwise.
            mass_drained: Mass leaving the tank over the step [kg].
            volume: Volume the fluid fills [m^3]. None for the tank volume.

        Returns:
            Specific enthalpy of the leaving fluid [J/kg].
        """
        if fluid_mass <= 0:
            return 0.0

        volume = self._get_volume(volume)
        temperature = self.get_temperature(fluid_mass, internal_energy, volume=volume)
        if not self.is_delivering_liquid(fluid_mass, internal_energy, volume=volume):
            return self._coolprop.get_enthalpy_at_temperature_density(
                temperature, fluid_mass / volume
            )

        liquid_enthalpy = self._coolprop.get_saturated_liquid_enthalpy(temperature)
        liquid_mass = self.get_liquid_mass(fluid_mass, internal_energy, volume=volume)
        if mass_drained <= liquid_mass:
            return liquid_enthalpy

        vapor_enthalpy = self._coolprop.get_saturated_vapor_enthalpy(temperature)
        liquid_fraction = liquid_mass / mass_drained
        return vapor_enthalpy + liquid_fraction * (liquid_enthalpy - vapor_enthalpy)

    def get_density(
        self,
        fluid_mass: float,
        internal_energy: float | None = None,
        *,
        volume: float | None = None,
    ) -> float:
        """
        Return fluid density [kg/m^3] for a given fluid state.

        1) An empty tank has zero density.
        2) Otherwise the fill state fixes the density: a partially liquid tank returns
            the saturated liquid density (the feed system pulls liquid from the bottom),
            and an all-vapor tank returns the bulk density.

        Args:
            fluid_mass: Current total mass of fluid in the tank [kg].
            internal_energy: Current internal energy of that fluid [J].
                Required for a tank running an energy balance, unused
                otherwise.
            volume: Volume the fluid fills [m^3]. None for the tank volume.

        Returns:
            Fluid density [kg/m^3].
        """
        if fluid_mass <= 0:
            return 0.0

        volume = self._get_volume(volume)
        if not self.is_delivering_liquid(fluid_mass, internal_energy, volume=volume):
            return fluid_mass / volume

        if self.isothermal:
            return self.saturated_liquid_density
        return self._get_fluid_state(
            fluid_mass, internal_energy, volume
        ).saturated_liquid_density

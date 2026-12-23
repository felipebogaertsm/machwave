"""Propellant tank held at a set pressure by regulated inert gas."""

import dataclasses
import functools
import typing
from collections.abc import Mapping

import scipy.optimize

import machwave.models.feed_systems.pressurant as pressurant_models
import machwave.models.feed_systems.tank as tank_models

if typing.TYPE_CHECKING:
    import machwave.models.feed_systems.lines as line_models
    import machwave.services.coolprop as coolprop_service

# stops the pressurant root find, scaled by the demand so it suits any time step
_DEMAND_RELATIVE_TOLERANCE = 1e-9
_DEMAND_BRACKET_GROWTH = 1.1
# far above a converged residual and far below the demand that cannot be met
_DEMAND_RESIDUAL_LIMIT = 1e-6


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class IdealPressureRegulator:
    """
    Regulator that holds its setpoint at any flow while its supply is above it.

    Once the supply is below the setpoint, the regulator is fully open and passes the
    supply pressure.

    Attributes:
        setpoint_pressure: Pressure the regulator holds in the ullage [Pa].
        supply: Supply the regulator takes its gas from. Regulators given the same
            supply object draw from it together.

    References:
        NASA SP-8112 (1975). Pressurization Systems for Liquid Rockets.
    """

    setpoint_pressure: float
    supply: pressurant_models.PressurantSupply

    def __post_init__(self) -> None:
        if self.setpoint_pressure <= 0.0:
            raise ValueError(
                "setpoint_pressure must be strictly positive, got "
                f"{self.setpoint_pressure}"
            )
        self.validate_supply()

    def validate_supply(self) -> None:
        """
        Validate the loaded supply against the setpoint.

        Raises:
            ValueError: If the setpoint is not below the initial pressure of the
                supply, or if the pressurant is not a gas at the setpoint.
        """
        supply_state = self.supply.initial_state
        if self.setpoint_pressure >= supply_state.pressure:
            raise ValueError(
                f"setpoint_pressure {self.setpoint_pressure} Pa must be below the "
                f"initial pressure of the supply, {supply_state.pressure} Pa"
            )
        if not self.supply.is_gas(
            temperature=supply_state.temperature, pressure=self.setpoint_pressure
        ):
            raise ValueError(
                f"{self.supply.pressurant_name} is not a gas at "
                f"{supply_state.temperature} K and a setpoint_pressure of "
                f"{self.setpoint_pressure} Pa"
            )

    def get_outlet_pressure(
        self, supply_state: pressurant_models.PressurantSupplyState
    ) -> float:
        """Return the pressure the regulator delivers at a supply state [Pa]."""
        return min(float(self.setpoint_pressure), supply_state.pressure)

    def get_delivery_density(
        self, supply_state: pressurant_models.PressurantSupplyState
    ) -> float:
        """
        Return the pressurant density as it reaches the ullage [kg/m^3].

        The gas arrives at the supply temperature and the outlet pressure.

        Args:
            supply_state: State of the supply the regulator draws from.

        Returns:
            Density at the outlet [kg/m^3].
        """
        outlet_pressure = self.get_outlet_pressure(supply_state)
        if outlet_pressure == supply_state.pressure:
            return supply_state.density
        return self.supply.get_density(
            temperature=supply_state.temperature, pressure=outlet_pressure
        )


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class _RegulatedFluids:
    """Fluid properties, with the inputs they were evaluated at."""

    inputs: tuple[
        float, float, float, float, str, pressurant_models.PressurantSupplyState
    ]
    temperature: float
    saturation_state: "coolprop_service.EquilibriumState"
    liquid_density: float
    initial_ullage_volume: float
    initial_ullage_mass: float


class RegulatedTank(tank_models.PropellantTank):
    """
    A tank of subcooled liquid held at the setpoint of a pressure regulator.

    Pressurant fills the volume the liquid leaves. The liquid stays at its loading
    temperature and its density at the setpoint, and does not evaporate into the
    ullage. The gas in the ullage before the liquid drains is not counted as delivered.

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
        Return the fluid properties at the current loading and regulator.

        They are rebuilt when any of them has changed, as when a Monte Carlo scenario
        samples them.
        """
        temperature = float(self.temperature)
        initial_supply_state = self.regulator.supply.initial_state
        # copied out, since Monte Carlo sampling writes to the regulator in place
        inputs = (
            temperature,
            float(self.volume),
            float(self.initial_fluid_mass),
            float(self.regulator.setpoint_pressure),
            self.regulator.supply.pressurant_name,
            initial_supply_state,
        )
        if self._fluids is not None and self._fluids.inputs == inputs:
            return self._fluids

        self.regulator.validate_supply()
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

        initial_ullage_volume = self.volume - self.initial_fluid_mass / liquid_density
        self._fluids = _RegulatedFluids(
            inputs=inputs,
            temperature=temperature,
            saturation_state=saturation_state,
            liquid_density=liquid_density,
            initial_ullage_volume=initial_ullage_volume,
            initial_ullage_mass=initial_ullage_volume
            * self.regulator.get_delivery_density(initial_supply_state),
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
            line_state: Fluid mass and ullage pressure of the line. The internal
                energy is unused.
            volume: Volume of the liquid and the ullage [m^3]. None for the tank
                volume.

        Returns:
            The tank fluid state, at the ullage pressure. An empty tank keeps that
            pressure, with zero density and liquid mass.

        Raises:
            ValueError: If the ullage pressure has fallen to the saturation pressure
                of the liquid, which would start to boil.
        """
        fluids = self._get_fluids()
        has_liquid = line_state.fluid_mass > 0.0
        pressure = self._get_ullage_pressure(line_state)
        if has_liquid and pressure <= fluids.saturation_state.pressure:
            raise ValueError(
                f"the tank pressure fell to {pressure} Pa, at or below the "
                f"saturation pressure of {self.fluid_name} at {fluids.temperature} K, "
                f"{fluids.saturation_state.pressure} Pa; use a larger pressurant "
                "pressurant tank or a higher initial pressure"
            )
        return tank_models.TankFluidState(
            fluid_mass=line_state.fluid_mass,
            volume=self.volume if volume is None else volume,
            temperature=fluids.temperature,
            pressure=pressure,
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

    def _get_ullage_pressure(self, line_state: "line_models.LineState") -> float:
        if line_state.ullage_pressure is None:
            return float(self.regulator.setpoint_pressure)
        return line_state.ullage_pressure

    def get_ullage_expansion(
        self, line_state: "line_models.LineState", *, mass_drained: float
    ) -> "UllageExpansion":
        """
        Return the expansion of the ullage as liquid drains.

        Args:
            line_state: State of the line at the start of the step.
            mass_drained: Liquid mass that leaves the tank over the step [kg].

        Returns:
            The ullage at the start of the step and the volume the liquid leaves.
        """
        fluids = self._get_fluids()
        volume_drained = (
            self.initial_fluid_mass - line_state.fluid_mass
        ) / fluids.liquid_density
        return UllageExpansion(
            regulator=self.regulator,
            initial_pressure=self._get_ullage_pressure(line_state),
            initial_volume=max(0.0, fluids.initial_ullage_volume + volume_drained),
            gas_mass=fluids.initial_ullage_mass + line_state.pressurant_mass,
            swept_volume=mass_drained / fluids.liquid_density,
        )


@dataclasses.dataclass(frozen=True, kw_only=True)
class UllageExpansion:
    """
    The ullage of a regulated tank over one step, as the liquid level falls.

    The gas already in the ullage expands at constant entropy, linearized about the
    start of the step, so the error falls with the step. Gas from the supply fills the
    rest, and none flows back.

    Attributes:
        regulator: Regulator that feeds the ullage.
        initial_pressure: Ullage pressure at the start of the step [Pa].
        initial_volume: Ullage volume at the start of the step [m^3].
        gas_mass: Pressurant mass in the ullage at the start of the step [kg].
        swept_volume: Volume the liquid leaves over the step [m^3].

    References:
        Cengel, Y. A., & Boles, M. A. (2015). Thermodynamics: An Engineering
        Approach, 8th ed., Ch. 17, for the speed of sound.
    """

    regulator: IdealPressureRegulator
    initial_pressure: float
    initial_volume: float
    gas_mass: float
    swept_volume: float

    @functools.cached_property
    def _speed_of_sound(self) -> float:
        return self.regulator.supply.get_speed_of_sound(
            density=self.gas_mass / self.initial_volume, pressure=self.initial_pressure
        )

    def _get_unfilled_volume(self, pressure: float) -> float:
        """
        Return the ullage volume its own gas leaves empty at a pressure [m^3].

        Negative where that gas would need more than the ullage volume.
        """
        if pressure >= self.initial_pressure or self.initial_volume <= 0.0:
            return self.swept_volume

        initial_density = self.gas_mass / self.initial_volume
        density = (
            initial_density
            + (pressure - self.initial_pressure) / self._speed_of_sound**2
        )
        return self.initial_volume + self.swept_volume - self.gas_mass / density

    def get_pressurant_demand(
        self, supply_state: pressurant_models.PressurantSupplyState
    ) -> float:
        """
        Return the pressurant the ullage takes over the step [kg].

        Args:
            supply_state: State of the supply at the end of the step.

        Returns:
            Pressurant mass [kg]. Zero where the ullage gas fills the volume itself.
        """
        unfilled_volume = self._get_unfilled_volume(
            self.regulator.get_outlet_pressure(supply_state)
        )
        if unfilled_volume <= 0.0:
            return 0.0
        return unfilled_volume * self.regulator.get_delivery_density(supply_state)

    def get_final_pressure(
        self, supply_state: pressurant_models.PressurantSupplyState
    ) -> float:
        """
        Return the ullage pressure at the end of the step [Pa].

        An ullage that takes no gas expands on its own and stays above the regulator
        outlet pressure.

        Args:
            supply_state: State of the supply at the end of the step.

        Returns:
            Ullage pressure [Pa].
        """
        if self.swept_volume <= 0.0:
            return self.initial_pressure
        outlet_pressure = self.regulator.get_outlet_pressure(supply_state)
        if self._get_unfilled_volume(outlet_pressure) >= 0.0:
            return outlet_pressure

        final_density = self.gas_mass / (self.initial_volume + self.swept_volume)
        density_change = final_density - self.gas_mass / self.initial_volume
        return self.initial_pressure + density_change * self._speed_of_sound**2


def solve_pressurant_delivery(
    supply: pressurant_models.PressurantSupply,
    *,
    mass_delivered: float,
    expansions: Mapping[str, UllageExpansion],
) -> tuple[dict[str, float], pressurant_models.PressurantSupplyState]:
    """
    Solve the pressurant every tank on one supply takes over a step.

    The mass that leaves the supply sets its state, and that state sets how much the
    tanks take.

    Args:
        supply: Supply the tanks draw from.
        mass_delivered: Pressurant mass drawn from the supply before the step [kg].
        expansions: Ullage expansion of every tank on the supply, keyed by line name.

    Returns:
        Pressurant mass each tank takes [kg], keyed by line name, and the state of
        the supply at the end of the step.

    Raises:
        ValueError: If the supply cannot deliver the pressurant.
    """

    # the bracket and the root find ask for the same draws
    @functools.cache
    def get_demands(
        drawn_mass: float,
    ) -> tuple[dict[str, float], pressurant_models.PressurantSupplyState]:
        supply_state = supply.get_state(mass_delivered + drawn_mass)
        demands = {
            name: expansion.get_pressurant_demand(supply_state)
            for name, expansion in expansions.items()
        }
        return demands, supply_state

    def get_residual(drawn_mass: float) -> float:
        try:
            demands, _ = get_demands(drawn_mass)
        except ValueError:
            # more than the supply can give, so the draw is above the root
            return drawn_mass
        return drawn_mass - sum(demands.values())

    initial_demands, _ = get_demands(0.0)
    upper_mass = sum(initial_demands.values())
    # an unlimited supply gives the same demand at any draw
    if get_residual(upper_mass) == 0.0:
        return get_demands(upper_mass)

    # the gas gets denser as the pressurant tank cools, so the demand can rise a little
    while get_residual(upper_mass) < 0.0:
        upper_mass *= _DEMAND_BRACKET_GROWTH
    drawn_mass = typing.cast(
        float,
        scipy.optimize.brentq(
            get_residual,
            0.0,
            upper_mass,
            xtol=_DEMAND_RELATIVE_TOLERANCE * upper_mass,
        ),
    )
    if abs(get_residual(drawn_mass)) > _DEMAND_RESIDUAL_LIMIT * upper_mass:
        # the root find stopped at the last draw the supply can give
        supply.get_state(mass_delivered + upper_mass)
    return get_demands(drawn_mass)

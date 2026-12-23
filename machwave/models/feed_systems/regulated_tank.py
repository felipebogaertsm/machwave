"""Propellant tank held at a set pressure by regulated inert gas."""

import dataclasses
import functools
import math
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
# far below the demand tolerance, which the ullage pressure feeds into
_ULLAGE_PRESSURE_RELATIVE_TOLERANCE = 1e-13


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class PressureRegulator:
    """
    Regulator that holds a tank near its setpoint while its supply is above it.

    The outlet pressure is linear in the flow and in the supply pressure, so the
    coefficients hold only over the range they were fitted to. With both at zero, the
    regulator holds the setpoint at any flow and supply pressure. Once the supply can no
    longer give the regulated pressure, the regulator is fully open and passes the
    supply pressure.

    Every tank has a regulator of its own, so tanks given the same regulator object do
    not add up their flows.

    Attributes:
        setpoint_pressure: Outlet pressure at zero flow and the initial supply pressure
            [Pa].
        supply: Supply the regulator takes its gas from. Regulators given the same
            supply object draw from it together.
        droop_coefficient: Fall of the outlet pressure per unit of pressurant mass flow
            [Pa s/kg].
        supply_pressure_coefficient: Rise of the outlet pressure per unit of fall of the
            supply pressure [-]. No effect on an unlimited supply.

    References:
        NASA SP-8112 (1975). Pressurization Systems for Liquid Rockets.
    """

    setpoint_pressure: float
    supply: pressurant_models.PressurantSupply
    droop_coefficient: float = 0.0
    supply_pressure_coefficient: float = 0.0

    def __post_init__(self) -> None:
        if self.setpoint_pressure <= 0.0:
            raise ValueError(
                "setpoint_pressure must be strictly positive, got "
                f"{self.setpoint_pressure}"
            )
        for name in ("droop_coefficient", "supply_pressure_coefficient"):
            if getattr(self, name) < 0.0:
                raise ValueError(
                    f"{name} must be non-negative, got {getattr(self, name)}"
                )
        self.validate_supply()

    def validate_supply(self) -> None:
        """
        Validate the loaded supply against the setpoint.

        Raises:
            ValueError: If the setpoint is not below the initial pressure of the
                supply, or if the pressurant is not a gas at the setpoint, before or
                after it expands across the regulator.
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
        self.supply.get_outlet_state(
            supply_state, outlet_pressure=float(self.setpoint_pressure)
        )

    def get_outlet_pressure(
        self,
        supply_state: pressurant_models.PressurantSupplyState,
        *,
        mass_flow: float = 0.0,
    ) -> float:
        """
        Return the pressure the regulator delivers [Pa].

        Args:
            supply_state: State of the supply the regulator draws from.
            mass_flow: Pressurant mass flow through the regulator [kg/s].

        Returns:
            Outlet pressure [Pa], no more than the supply pressure.
        """
        regulated_pressure = (
            float(self.setpoint_pressure) - float(self.droop_coefficient) * mass_flow
        )
        # an unlimited supply is always at an infinite pressure
        if math.isfinite(supply_state.pressure):
            regulated_pressure += float(self.supply_pressure_coefficient) * (
                self.supply.initial_state.pressure - supply_state.pressure
            )
        return min(regulated_pressure, supply_state.pressure)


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
    ullage. The gas in the ullage before the liquid drains is at the initial supply
    temperature and is not counted as delivered.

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
        regulator: PressureRegulator,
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
            * self.regulator.supply.get_density(
                temperature=initial_supply_state.temperature,
                pressure=setpoint_pressure,
            ),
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
                f"{fluids.saturation_state.pressure} Pa; use a smaller droop, a "
                "larger pressurant tank or a higher initial pressure"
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
        self,
        line_state: "line_models.LineState",
        *,
        mass_drained: float,
        time_step: float,
    ) -> "UllageExpansion":
        """
        Return the expansion of the ullage as liquid drains.

        Args:
            line_state: State of the line at the start of the step.
            mass_drained: Liquid mass that leaves the tank over the step [kg].
            time_step: Time increment [s].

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
            time_step=time_step,
        )


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class PressurantDelivery:
    """
    What one tank takes from its regulator over a step.

    Attributes:
        mass: Pressurant mass delivered to the ullage [kg].
        ullage_pressure: Ullage pressure at the end of the step [Pa].
    """

    mass: float
    ullage_pressure: float


@dataclasses.dataclass(frozen=True, kw_only=True)
class UllageExpansion:
    """
    The ullage of a regulated tank over one step, as the liquid level falls.

    The gas already in the ullage expands or is compressed at constant entropy,
    linearized about the start of the step, and the density of the delivered gas scales
    with the pressure, so the error falls with the step. Gas from the supply fills the
    rest, and none flows back.

    Attributes:
        regulator: Regulator that feeds the ullage.
        initial_pressure: Ullage pressure at the start of the step [Pa].
        initial_volume: Ullage volume at the start of the step [m^3].
        gas_mass: Pressurant mass in the ullage at the start of the step [kg].
        swept_volume: Volume the liquid leaves over the step [m^3].
        time_step: Time increment [s].

    References:
        Cengel, Y. A., & Boles, M. A. (2015). Thermodynamics: An Engineering
        Approach, 8th ed., Ch. 17, for the speed of sound.
    """

    regulator: PressureRegulator
    initial_pressure: float
    initial_volume: float
    gas_mass: float
    swept_volume: float
    time_step: float

    @functools.cached_property
    def _speed_of_sound(self) -> float:
        return self.regulator.supply.get_speed_of_sound(
            density=self.gas_mass / self.initial_volume, pressure=self.initial_pressure
        )

    @functools.cached_property
    def _undelivered_pressure(self) -> float:
        """Pressure at the end of the step if the ullage takes no gas [Pa]."""
        if self.swept_volume <= 0.0:
            return self.initial_pressure
        if self.initial_volume <= 0.0:
            return 0.0
        final_density = self.gas_mass / (self.initial_volume + self.swept_volume)
        density_change = final_density - self.gas_mass / self.initial_volume
        return max(
            0.0, self.initial_pressure + density_change * self._speed_of_sound**2
        )

    def _get_unfilled_volume(self, pressure: float) -> float:
        """Return the ullage volume its own gas leaves empty at a pressure [m^3]."""
        if pressure == self.initial_pressure or self.initial_volume <= 0.0:
            return self.swept_volume

        density = (
            self.gas_mass / self.initial_volume
            + (pressure - self.initial_pressure) / self._speed_of_sound**2
        )
        return self.initial_volume + self.swept_volume - self.gas_mass / density

    def _get_outlet_state(
        self, supply_state: pressurant_models.PressurantSupplyState
    ) -> pressurant_models.PressurantSupplyState:
        """Return the gas at the lower of the ullage and no-flow outlet pressures."""
        return self.regulator.supply.get_outlet_state(
            supply_state,
            outlet_pressure=min(
                self.initial_pressure, self.regulator.get_outlet_pressure(supply_state)
            ),
        )

    def _get_demand_at_pressure(
        self, pressure: float, outlet_state: pressurant_models.PressurantSupplyState
    ) -> float:
        """Return the pressurant that brings the ullage to a pressure [kg]."""
        if pressure <= self._undelivered_pressure:
            return 0.0
        # one flash per supply state, since the pressure changes little over a step
        density = outlet_state.density * (pressure / outlet_state.pressure)
        return max(0.0, self._get_unfilled_volume(pressure)) * density

    def get_delivery(
        self, supply_state: pressurant_models.PressurantSupplyState
    ) -> PressurantDelivery:
        """
        Return the pressurant the ullage takes and the pressure it ends the step at.

        An ullage that takes no gas expands on its own and stays above the regulator
        outlet pressure.

        Args:
            supply_state: State of the supply at the end of the step.

        Returns:
            Pressurant mass and final ullage pressure.
        """
        no_flow_pressure = self.regulator.get_outlet_pressure(supply_state)
        if self._undelivered_pressure >= no_flow_pressure:
            return PressurantDelivery(
                mass=0.0, ullage_pressure=self._undelivered_pressure
            )

        outlet_state = self._get_outlet_state(supply_state)

        def get_residual(pressure: float) -> float:
            demand = self._get_demand_at_pressure(pressure, outlet_state)
            return pressure - self.regulator.get_outlet_pressure(
                supply_state, mass_flow=demand / self.time_step
            )

        # no droop, or a regulator that stays fully open at this flow
        if get_residual(no_flow_pressure) <= 0.0:
            return PressurantDelivery(
                mass=self._get_demand_at_pressure(no_flow_pressure, outlet_state),
                ullage_pressure=no_flow_pressure,
            )

        pressure = typing.cast(
            float,
            scipy.optimize.brentq(
                get_residual,
                self._undelivered_pressure,
                no_flow_pressure,
                xtol=_ULLAGE_PRESSURE_RELATIVE_TOLERANCE * no_flow_pressure,
            ),
        )
        return PressurantDelivery(
            mass=self._get_demand_at_pressure(pressure, outlet_state),
            ullage_pressure=pressure,
        )


def solve_pressurant_delivery(
    supply: pressurant_models.PressurantSupply,
    *,
    mass_delivered: float,
    expansions: Mapping[str, UllageExpansion],
) -> dict[str, PressurantDelivery]:
    """
    Solve the pressurant every tank on one supply takes over a step.

    The mass that leaves the supply sets its state, and that state sets how much the
    tanks take.

    Args:
        supply: Supply the tanks draw from.
        mass_delivered: Pressurant mass drawn from the supply before the step [kg].
        expansions: Ullage expansion of every tank on the supply, keyed by line name.

    Returns:
        Pressurant mass each tank takes and its final ullage pressure, keyed by line
        name.

    Raises:
        ValueError: If the supply cannot deliver the pressurant.
    """

    # the bracket and the root find ask for the same draws
    @functools.cache
    def get_deliveries(drawn_mass: float) -> dict[str, PressurantDelivery]:
        supply_state = supply.get_state(mass_delivered + drawn_mass)
        return {
            name: expansion.get_delivery(supply_state)
            for name, expansion in expansions.items()
        }

    def get_demand(drawn_mass: float) -> float:
        return sum(delivery.mass for delivery in get_deliveries(drawn_mass).values())

    def get_residual(drawn_mass: float) -> float:
        try:
            return drawn_mass - get_demand(drawn_mass)
        except ValueError:
            # more than the supply can give, so the draw is above the root
            return drawn_mass

    upper_mass = get_demand(0.0)
    # an unlimited supply gives the same demand at any draw
    if get_residual(upper_mass) == 0.0:
        return get_deliveries(upper_mass)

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
        get_deliveries(upper_mass)
    return get_deliveries(drawn_mass)

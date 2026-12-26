"""Propellant lines and the state the integrator carries for each of them."""

import abc
import dataclasses
import functools

import numpy as np
import numpy.typing as npt

import machwave.common.fluid_state as fluid_state_models
import machwave.core.geometric as geometric
import machwave.core.mechanics as mechanics
import machwave.models.feed_systems.components.regenerative_jacket as jacket_models
import machwave.models.feed_systems.tank as tank_models
import machwave.models.propellants.components as propellant_components

# CoolProp rejects a pressure and temperature this close to the saturation curve
_SATURATION_PRESSURE_MARGIN = 1e-5  # [-]


# the outlet temperature holds over a step, so its trial flows share one lookup
@functools.lru_cache(maxsize=32)
def _get_saturated_liquid_pressure_and_density(
    fluid_name: str, temperature: float
) -> tuple[float, float]:
    import machwave.services.coolprop as coolprop_service

    coolprop = coolprop_service.CoolPropService(fluid_name)
    return (
        coolprop.get_saturation_pressure(temperature),
        coolprop.get_saturated_liquid_density(temperature),
    )


def _is_at_or_below_saturation_pressure(
    *, fluid_name: str, temperature: float, pressure: float
) -> bool:
    """Whether a fluid below its critical temperature is saturated or vapor."""
    saturation_pressure, _ = _get_saturated_liquid_pressure_and_density(
        fluid_name, temperature
    )
    return pressure <= saturation_pressure * (1.0 + _SATURATION_PRESSURE_MARGIN)


def _get_jacket_outlet_density(
    *, fluid_name: str, temperature: float, pressure: float
) -> float:
    """
    Density of the coolant at the jacket outlet [kg/m^3].

    Below the saturation pressure it stays at the saturated liquid density, so the line
    flow solve sees no jump at a trial flow that would boil the coolant.
    """
    import machwave.services.coolprop as coolprop_service

    coolprop = coolprop_service.CoolPropService(fluid_name)
    if (
        temperature < coolprop.get_critical_temperature()
        and _is_at_or_below_saturation_pressure(
            fluid_name=fluid_name, temperature=temperature, pressure=pressure
        )
    ):
        return _get_saturated_liquid_pressure_and_density(fluid_name, temperature)[1]
    return coolprop.get_density_at_temperature_pressure(temperature, pressure)


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class LineState:
    """
    The propellant a line still holds at one point in the integration.

    Attributes:
        fluid_mass: Mass of fluid left in the tank [kg].
        internal_energy: Internal energy of that fluid [J]. None for an
            isothermal tank, which runs no energy balance.
        pressurant_mass: Pressurant mass delivered to the tank so far [kg].
        ullage_pressure: Pressure of the pressurant in a regulated tank [Pa]. None
            before the first step, where the tank is at its setpoint, and for a tank
            that pressurizes itself.
    """

    fluid_mass: float
    internal_energy: float | None = None
    pressurant_mass: float = 0.0
    ullage_pressure: float | None = None

    def __post_init__(self) -> None:
        if self.fluid_mass < 0.0:
            raise ValueError(f"fluid_mass must be non-negative, got {self.fluid_mass}")


class LineResistance(abc.ABC):
    """
    Hydraulic resistance of the plumbing between a tank and the injector.

    Every subclass defines `get_pressure_drop`, the pressure the line loses at a given
    flow.
    """

    @property
    def depends_on_flow(self) -> bool:
        """Whether the pressure drop changes with the flow. True unless overridden."""
        return True

    @abc.abstractmethod
    def get_pressure_drop(self, mass_flow: float, density: float) -> float:
        """
        Pressure the line loses at the given flow [Pa].

        Args:
            mass_flow: Mass flow through the line [kg/s].
            density: Density of the fluid in the line [kg/m^3].

        Returns:
            Pressure drop along the line [Pa].
        """


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class FixedPressureDrop(LineResistance):
    """
    Line that loses the same pressure at every flow.

    The drop is stated for the design flow and holds away from it.

    Attributes:
        pressure_drop: Line pressure drop [Pa].
    """

    pressure_drop: float

    def __post_init__(self) -> None:
        if self.pressure_drop < 0.0:
            raise ValueError(
                f"pressure_drop must be non-negative, got {self.pressure_drop}"
            )

    def get_pressure_drop(self, mass_flow: float, density: float) -> float:
        """
        Pressure the line loses at the given flow [Pa].

        Args:
            mass_flow: Mass flow through the line [kg/s].
            density: Density of the fluid in the line [kg/m^3].

        Returns:
            The stated pressure drop [Pa], whatever the flow.
        """
        return self.pressure_drop

    @property
    def depends_on_flow(self) -> bool:  # noqa: D102
        return False  # the drop is the same at every flow


LOSSLESS_LINE = FixedPressureDrop(pressure_drop=0.0)


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class QuadraticLoss(LineResistance):
    """
    Line that loses pressure with the square of its flow.

    Follows the loss coefficient method. The loss coefficient lumps the friction and
    fitting losses, referred to one flow area. Assumes incompressible flow and a loss
    coefficient independent of the Reynolds number, as in fully turbulent flow.

    Attributes:
        loss_coefficient: Total loss coefficient, referred to the flow area [-].
        flow_area: Flow area the loss coefficient is referred to [m^2].

    References:
        Idelchik, I. E. (1996). Handbook of Hydraulic Resistance, 3rd edition,
            Chapter 1.
    """

    loss_coefficient: float
    flow_area: float

    def __post_init__(self) -> None:
        if self.loss_coefficient < 0.0:
            raise ValueError(
                f"loss_coefficient must be non-negative, got {self.loss_coefficient}"
            )
        if self.flow_area <= 0.0:
            raise ValueError(
                f"flow_area must be strictly positive, got {self.flow_area}"
            )

    @classmethod
    def from_design_point(
        cls,
        *,
        pressure_drop: float,
        mass_flow: float,
        density: float,
        flow_area: float,
    ) -> "QuadraticLoss":
        """
        Build the loss that drops a stated pressure at a design flow.

        Args:
            pressure_drop: Line pressure drop at the design point [Pa].
            mass_flow: Design mass flow [kg/s].
            density: Fluid density at the design point [kg/m^3].
            flow_area: Flow area the loss coefficient is referred to [m^2].

        Returns:
            The loss that drops `pressure_drop` at `mass_flow`.

        Raises:
            ValueError: If the pressure drop is negative, or if the design
                mass flow, the density or the flow area is not strictly
                positive.
        """
        if pressure_drop < 0.0:
            raise ValueError(f"pressure_drop must be non-negative, got {pressure_drop}")
        if mass_flow <= 0.0:
            raise ValueError(f"mass_flow must be strictly positive, got {mass_flow}")
        if density <= 0.0:
            raise ValueError(f"density must be strictly positive, got {density}")

        return cls(
            loss_coefficient=2.0
            * density
            * flow_area**2
            * pressure_drop
            / mass_flow**2,
            flow_area=flow_area,
        )

    def get_pressure_drop(self, mass_flow: float, density: float) -> float:
        """
        Pressure the line loses at the given flow [Pa].

        Args:
            mass_flow: Mass flow through the line [kg/s].
            density: Density of the fluid in the line [kg/m^3].

        Returns:
            Pressure drop along the line [Pa]. Zero at zero flow, whatever the
            density.

        Raises:
            ValueError: If the density is not strictly positive while the line
                flows.
        """
        if mass_flow == 0.0:
            return 0.0
        if density <= 0.0:
            raise ValueError(f"density must be strictly positive, got {density}")

        return (
            self.loss_coefficient * mass_flow**2 / (2.0 * density * self.flow_area**2)
        )


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class TankPlacement:
    """
    The cylinder a tank spans and where it sits along the engine axis.

    Attributes:
        inner_diameter: Tank inner diameter [m]. The tank length follows from the
            tank volume.
        nozzle_exit_to_aft_end_distance: Axial distance from the nozzle exit plane to
            the aft end of the tank, the end nearest the nozzle [m].
    """

    inner_diameter: float
    nozzle_exit_to_aft_end_distance: float

    def __post_init__(self) -> None:
        if self.inner_diameter <= 0.0:
            raise ValueError(
                f"inner_diameter must be strictly positive, got {self.inner_diameter}"
            )
        if self.nozzle_exit_to_aft_end_distance < 0.0:
            raise ValueError(
                "nozzle_exit_to_aft_end_distance must be non-negative, got "
                f"{self.nozzle_exit_to_aft_end_distance}"
            )


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class PropellantLine:
    """
    One propellant on its way from a tank to the injector.

    Attributes:
        name: Line name, which keys the line across the feed system, the
            injector and the simulation state.
        role: Whether the line carries an oxidizer, a fuel, or an additive such
            as a triliquid diluent or a coolant.
        tank: Tank the line draws from.
        resistance: Hydraulic resistance of the line from the tank to the
            injector, or to the jacket if there is one. Defaults to a zero fixed
            pressure drop.
        jacket: Regenerative cooling jacket between the line loss and the injector.
            Optional.
        tank_placement: Geometry and position of the tank in the engine. Optional.
            The internal ballistics simulation does not use it.
    """

    name: str
    role: propellant_components.ComponentRole
    tank: tank_models.PropellantTank
    resistance: LineResistance = LOSSLESS_LINE
    jacket: jacket_models.RegenerativeJacketSpec | None = None
    tank_placement: TankPlacement | None = None

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("name must be a non-empty string")

        object.__setattr__(self, "role", propellant_components.ComponentRole(self.role))

    @property
    def initial_state(self) -> LineState:
        """The line state the integrator starts from, as the tank was loaded."""
        return LineState(
            fluid_mass=self.tank.initial_fluid_mass,
            internal_energy=(
                None if self.tank.isothermal else self.tank.initial_internal_energy
            ),
        )

    @property
    def jacket_pressure_drop(self) -> float:
        """Pressure drop across the jacket [Pa]. Zero without one."""
        return 0.0 if self.jacket is None else self.jacket.pressure_drop

    def get_injector_inlet_temperature(self, head_temperature: float) -> float:
        """
        Return the propellant temperature at the injector inlet [K].

        Args:
            head_temperature: Temperature at the head of the line [K].

        Returns:
            Jacket outlet temperature [K]. The head temperature without a jacket.
        """
        if self.jacket is None:
            return head_temperature
        return head_temperature + self.jacket.coolant_temperature_rise

    def get_injector_inlet_state(
        self, head_state: fluid_state_models.FluidState, *, line_loss: float
    ) -> fluid_state_models.FluidState:
        """
        Return the propellant state at the injector inlet.

        Args:
            head_state: Propellant state at the head of the line.
            line_loss: Pressure the line loses ahead of the jacket [Pa].

        Returns:
            The head state less the line loss. With a jacket, also less its pressure
            drop, at its outlet temperature and the density there. An inlet pressure
            at or below zero passes no flow and leaves the head state unheated.

        Raises:
            MissingOptionalDependencyError: If the line has a jacket and the `liquid`
                extra is not installed.
        """
        pressure = head_state.pressure - line_loss - self.jacket_pressure_drop
        if self.jacket is None or pressure <= 0.0:
            return dataclasses.replace(head_state, pressure=pressure)

        temperature = self.get_injector_inlet_temperature(head_state.temperature)
        return fluid_state_models.FluidState(
            fluid_name=head_state.fluid_name,
            pressure=pressure,
            temperature=temperature,
            density=_get_jacket_outlet_density(
                fluid_name=head_state.fluid_name,
                temperature=temperature,
                pressure=pressure,
            ),
        )

    def get_jacket_heat_pickup(
        self, head_state: fluid_state_models.FluidState, *, mass_flow: float
    ) -> float:
        """
        Return the heat the coolant absorbs across the jacket [W].

        Args:
            head_state: Propellant state at the head of the line.
            mass_flow: Mass flow through the line [kg/s].

        Returns:
            Mass flow times the enthalpy rise from the jacket inlet to its outlet [W].
            Zero without a jacket or without flow.

        Raises:
            ValueError: If the coolant reaches its saturation temperature at a
                subcritical jacket outlet pressure.
            MissingOptionalDependencyError: If the line has a jacket and the `liquid`
                extra is not installed.

        References:
            Cengel, Y. A., & Boles, M. A. (2015). Thermodynamics: An Engineering
            Approach, 8th ed., Ch. 5.
        """
        if self.jacket is None or mass_flow <= 0.0:
            return 0.0
        import machwave.services.coolprop as coolprop_service

        coolprop = coolprop_service.CoolPropService(head_state.fluid_name)
        line_loss = self.resistance.get_pressure_drop(mass_flow, head_state.density)
        outlet = self.get_injector_inlet_state(head_state, line_loss=line_loss)
        if outlet.pressure < coolprop.get_critical_pressure() and (
            outlet.temperature >= coolprop.get_critical_temperature()
            or _is_at_or_below_saturation_pressure(
                fluid_name=outlet.fluid_name,
                temperature=outlet.temperature,
                pressure=outlet.pressure,
            )
        ):
            saturation_temperature = coolprop.get_saturation_temperature(
                outlet.pressure
            )
            raise ValueError(
                f"the coolant of line {self.name!r} boils in its jacket: "
                f"{outlet.fluid_name} leaves at {outlet.temperature:.2f} K, at or "
                f"above its saturation temperature of {saturation_temperature:.2f} K "
                f"at {outlet.pressure:.0f} Pa"
            )
        return mass_flow * (
            coolprop.get_enthalpy_at_temperature_pressure(
                outlet.temperature, outlet.pressure
            )
            - coolprop.get_enthalpy_at_temperature_pressure(
                head_state.temperature, head_state.pressure - line_loss
            )
        )

    def get_mass_properties(
        self,
        tank_state: tank_models.TankFluidState,
        *,
        placement: TankPlacement,
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """
        Return the center of gravity and inertia of the propellant in the tank.

        The fluid fills a cylinder of the placement bore, starting at its aft end and
        as long as the fluid volume over the bore area. Each phase is a uniform
        cylinder spanning the bore, with the liquid aft and the vapor ahead of it.
        Tank walls are not included.

        Args:
            tank_state: State of the fluid in the tank, from its `get_state`.
            placement: Bore and aft end of the volume the fluid fills.

        Returns:
            The center of gravity [m] in the engine frame, measured from the nozzle
            exit with positive x pointing toward the injector, and the 3x3 inertia
            tensor about it [kg-m^2]. An empty tank gives a NaN center of gravity
            and zero inertia.

        References:
            Meriam, J. L., & Kraige, L. G. (2012). Engineering Mechanics: Dynamics,
            7th ed., Appendix B and Appendix D, Table D/4.
        """
        fluid_mass = tank_state.fluid_mass
        if fluid_mass <= 0.0:
            return np.full(3, np.nan), np.zeros((3, 3), dtype=np.float64)

        bore_area = geometric.get_circle_area(placement.inner_diameter)
        fill_length = tank_state.volume / bore_area

        # the tank rejects a loading beyond its overfill tolerance; one within it is
        # all liquid
        liquid_mass = min(tank_state.liquid_mass, fluid_mass)
        liquid_length = 0.0
        if liquid_mass > 0.0:
            liquid_length = min(
                liquid_mass / tank_state.density / bore_area, fill_length
            )

        radius = placement.inner_diameter / 2
        aft_end = placement.nozzle_exit_to_aft_end_distance
        vapor_mass = fluid_mass - liquid_mass
        vapor_length = fill_length - liquid_length
        return mechanics.get_combined_mass_properties(
            masses=(liquid_mass, vapor_mass),
            centers_of_gravity=(
                np.array([aft_end + liquid_length / 2, 0.0, 0.0]),
                np.array([aft_end + liquid_length + vapor_length / 2, 0.0, 0.0]),
            ),
            moments_of_inertia=(
                mechanics.get_solid_cylinder_moment_of_inertia(
                    liquid_mass, liquid_length, radius
                ),
                mechanics.get_solid_cylinder_moment_of_inertia(
                    vapor_mass, vapor_length, radius
                ),
            ),
        )

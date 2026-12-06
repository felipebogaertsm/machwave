"""Propellant lines and the state the integrator carries for each of them."""

import abc
import dataclasses

import numpy as np
import numpy.typing as npt

import machwave.core.geometric as geometric
import machwave.core.mechanics as mechanics
import machwave.models.feed_systems.tank as tank_models
import machwave.models.propellants.components as propellant_components

OVERFILL_ROUND_OFF_TOLERANCE = 1e-9


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class LineState:
    """
    The propellant a line still holds at one point in the integration.

    Attributes:
        fluid_mass: Mass of fluid left in the tank [kg].
        internal_energy: Internal energy of that fluid [J]. None for an
            isothermal tank, which runs no energy balance.
    """

    fluid_mass: float
    internal_energy: float | None = None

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
            injector. Defaults to a zero fixed pressure drop.
        tank_placement: Geometry and position of the tank in the engine. Optional.
            The internal ballistics simulation does not use it.
    """

    name: str
    role: propellant_components.ComponentRole
    tank: tank_models.Tank
    resistance: LineResistance = LOSSLESS_LINE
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

    def get_mass_properties(
        self, line_state: LineState, *, volume: float | None = None
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """
        Return the center of gravity and inertia of the propellant in the tank.

        Each phase is a uniform cylinder spanning the bore. The liquid sits at the aft
        end of the tank and the vapor ahead of it. Tank walls are not included.

        Args:
            line_state: Fluid mass and internal energy of the line.
            volume: Volume the fluid fills [m^3]. None for the tank volume. The
                phases stay within the placed tank.

        Returns:
            The center of gravity [m] in the engine frame, measured from the nozzle
            exit with positive x pointing toward the injector, and the 3x3 inertia
            tensor about it [kg-m^2]. An empty tank gives a NaN center of gravity
            and zero inertia.

        Raises:
            ValueError: If the line has no tank placement, or if the fill is denser
                than the liquid by more than the tank `overfill_tolerance`.

        References:
            Meriam, J. L., & Kraige, L. G. (2012). Engineering Mechanics: Dynamics,
            7th ed., Appendix B and Appendix D, Table D/4.
        """
        tank_placement = self.tank_placement
        if tank_placement is None:
            raise ValueError(f"line {self.name!r} has no tank_placement")

        fluid_mass = line_state.fluid_mass
        if fluid_mass <= 0.0:
            return np.full(3, np.nan), np.zeros((3, 3), dtype=np.float64)

        internal_energy = line_state.internal_energy
        fluid_volume = self.tank.volume if volume is None else volume
        bore_area = geometric.get_circle_area(tank_placement.inner_diameter)
        tank_length = self.tank.volume / bore_area

        liquid_mass = self.tank.get_liquid_mass(
            fluid_mass, internal_energy, volume=fluid_volume
        )
        liquid_length = 0.0
        if liquid_mass > 0.0:
            liquid_density = self.tank.get_density(
                fluid_mass, internal_energy, volume=fluid_volume
            )
            bulk_density = fluid_mass / fluid_volume
            max_bulk_density = (
                liquid_density
                * (1 + self.tank.overfill_tolerance)
                * (1 + OVERFILL_ROUND_OFF_TOLERANCE)
            )
            if bulk_density > max_bulk_density:
                raise ValueError(
                    f"line {self.name!r} is overfilled: bulk density "
                    f"{bulk_density:.1f} kg/m^3 exceeds the liquid density "
                    f"{liquid_density:.1f} kg/m^3 by more than the tank "
                    f"overfill_tolerance of {self.tank.overfill_tolerance}"
                )
            # an overfill within tolerance is all liquid, filling the tank
            liquid_mass = min(liquid_mass, fluid_mass)
            liquid_length = min(liquid_mass / liquid_density / bore_area, tank_length)

        tank_radius = tank_placement.inner_diameter / 2
        aft_end = tank_placement.nozzle_exit_to_aft_end_distance
        vapor_mass = fluid_mass - liquid_mass
        vapor_length = tank_length - liquid_length
        return mechanics.get_combined_mass_properties(
            masses=(liquid_mass, vapor_mass),
            centers_of_gravity=(
                np.array([aft_end + liquid_length / 2, 0.0, 0.0]),
                np.array([aft_end + liquid_length + vapor_length / 2, 0.0, 0.0]),
            ),
            moments_of_inertia=(
                mechanics.get_solid_cylinder_moment_of_inertia(
                    liquid_mass, liquid_length, tank_radius
                ),
                mechanics.get_solid_cylinder_moment_of_inertia(
                    vapor_mass, vapor_length, tank_radius
                ),
            ),
        )

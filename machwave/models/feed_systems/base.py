import dataclasses
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from typing import cast

import numpy as np
import numpy.typing as npt
import scipy.optimize

import machwave.common.fluid_state as fluid_state_models
import machwave.core.mechanics as mechanics
import machwave.models.feed_systems.lines as line_models
import machwave.models.feed_systems.pressurant as pressurant_models
import machwave.models.feed_systems.regulated_tank as regulated_tank_models
import machwave.models.feed_systems.tank as tank_models
import machwave.models.propellants.components as propellant_components
import machwave.models.thrust_chamber.injector as injector_models

# stops the line flow root find, scaled by the lossless flow so it suits any line size
_LINE_FLOW_RELATIVE_TOLERANCE = 1e-8


def _get_line_mass_flow(
    chamber_pressure: float,
    *,
    element: injector_models.InjectorElement,
    line: line_models.PropellantLine,
    head_state: fluid_state_models.FluidState,
    lossless_flow: float,
    saturated_inlet_flux_maximum: tuple[float, float] | None = None,
    vapor_pressure: float | None = None,
) -> float:
    """
    Flow a line delivers through its injector element [kg/s].

    The element sees the injector inlet state of the line at the same flow. An
    element that passes no less at the lower inlet pressure keeps the lossless flow.

    Args:
        chamber_pressure: Chamber pressure [Pa].
        element: Injector element the line flows through.
        line: Line that feeds the element.
        head_state: Propellant state at the head of the line, with no
            line loss taken.
        lossless_flow: Flow the element passes with no line loss [kg/s].
        saturated_inlet_flux_maximum: Result of
            `InjectorElement.get_saturated_inlet_flux_maximum` at the injector inlet
            temperature and chamber pressure, shared by every inlet of the solve.
        vapor_pressure: Result of `InjectorElement.get_vapor_pressure` at the injector
            inlet temperature, shared by every inlet of the solve.

    Returns:
        Mass flow rate of the line [kg/s]. The lossless flow itself when it is not
        positive.
    """
    if lossless_flow <= 0.0:
        return lossless_flow

    resistance = line.resistance

    def get_element_flow(line_loss: float) -> float:
        return element.get_mass_flow(
            inlet=line.get_injector_inlet_state(head_state, line_loss=line_loss),
            chamber_pressure=chamber_pressure,
            saturated_inlet_flux_maximum=saturated_inlet_flux_maximum,
            vapor_pressure=vapor_pressure,
        )

    # the root find costs several element evaluations, each a CoolProp call for a
    # two-phase element, and gives only an approximation of this exact answer
    if not resistance.depends_on_flow:
        fixed_drop = resistance.get_pressure_drop(lossless_flow, head_state.density)
        return lossless_flow if fixed_drop == 0.0 else get_element_flow(fixed_drop)

    def get_flow_residual(mass_flow: float) -> float:
        return mass_flow - get_element_flow(
            resistance.get_pressure_drop(mass_flow, head_state.density)
        )

    if get_flow_residual(lossless_flow) <= 0.0:
        return lossless_flow

    return cast(
        float,
        scipy.optimize.brentq(
            get_flow_residual,
            0.0,
            lossless_flow,
            xtol=_LINE_FLOW_RELATIVE_TOLERANCE * lossless_flow,
        ),
    )


class FeedSystem(ABC):
    """
    Abstract base class for the feed system of a rocket engine.

    The system delivers one `PropellantLine` per propellant, keyed by line
    name, and solves every line together: a cycle couples its lines
    physically, as the stacked-tank piston ties the fuel pressure to the
    oxidizer ullage pressure.
    """

    def __init__(self, lines: Sequence[line_models.PropellantLine]):
        """
        Initialize the feed system with the lines it delivers.

        Args:
            lines: Propellant lines the system feeds, one per propellant.

        Raises:
            ValueError: If no line was given, or if two lines share a name.
        """
        self.lines: dict[str, line_models.PropellantLine] = {
            line.name: line for line in lines
        }

        if not lines:
            raise ValueError("lines must hold at least one propellant line")
        if len(self.lines) != len(lines):
            raise ValueError(
                f"line names must be unique, got {[line.name for line in lines]}"
            )

    def get_initial_propellant_mass(self) -> float:
        """Compute and return the initial propellant mass in the system [kg]."""
        return sum(line.tank.initial_fluid_mass for line in self.lines.values())

    def get_tank_volumes(self, fluid_masses: Mapping[str, float]) -> dict[str, float]:
        """
        Return the volume the fluid of every line fills [m^3].

        Each tank fills its own volume. A cycle whose tank boundaries move, such
        as a piston between two tanks, overrides this.

        Args:
            fluid_masses: Fluid mass of every line [kg], keyed by line name.

        Returns:
            Volume of every line's fluid [m^3], keyed by line name.
        """
        return {name: line.tank.volume for name, line in self.lines.items()}

    def get_lines_with_role(
        self, role: propellant_components.ComponentRole
    ) -> tuple[line_models.PropellantLine, ...]:
        """Return every line carrying the given role, in the order they were given."""
        return tuple(line for line in self.lines.values() if line.role == role)

    def get_tank_states(
        self, line_states: Mapping[str, line_models.LineState]
    ) -> dict[str, tank_models.TankFluidState]:
        """
        Return the state of the fluid in every tank.

        Each line's fluid fills the volume `get_tank_volumes` gives. Every other
        query of the system reads these states, so each tank is resolved once.

        Args:
            line_states: State of every line, keyed by line name.

        Returns:
            Tank fluid state of every line, keyed by line name.

        Raises:
            ValueError: If any line of the system has no state.
        """
        missing = [name for name in self.lines if name not in line_states]
        if missing:
            raise ValueError(f"no line state was given for {missing}")

        volumes = self.get_tank_volumes(
            {name: state.fluid_mass for name, state in line_states.items()}
        )
        return {
            name: line.tank.get_state(line_states[name], volume=volumes[name])
            for name, line in self.lines.items()
        }

    @property
    def regulated_tanks(self) -> dict[str, regulated_tank_models.RegulatedTank]:
        """Tank of every line a pressure regulator holds, keyed by line name."""
        return {
            name: line.tank
            for name, line in self.lines.items()
            if isinstance(line.tank, regulated_tank_models.RegulatedTank)
        }

    def get_pressurant_supply_states(
        self, line_states: Mapping[str, line_models.LineState]
    ) -> dict[str, pressurant_models.PressurantSupplyState]:
        """
        Return the state of the supply behind every regulated tank.

        Args:
            line_states: State of every line, keyed by line name.

        Returns:
            Supply state, keyed by line name. Lines on one supply share its state.
        """
        supply_states = {}
        for supply, names in self._get_line_names_per_supply():
            supply_state = supply.get_state(
                sum(line_states[name].pressurant_mass for name in names)
            )
            supply_states.update(dict.fromkeys(names, supply_state))
        return supply_states

    def _get_line_names_per_supply(
        self,
    ) -> list[tuple[pressurant_models.PressurantSupply, list[str]]]:
        """Every pressurant supply with the names of the lines that draw from it."""
        # by identity, since two equal pressurant tanks are still two pressurant tanks
        lines_per_supply: dict[
            int, tuple[pressurant_models.PressurantSupply, list[str]]
        ] = {}
        for name, tank in self.regulated_tanks.items():
            supply = tank.regulator.supply
            lines_per_supply.setdefault(id(supply), (supply, []))[1].append(name)
        return list(lines_per_supply.values())

    def get_drained_line_states(
        self,
        line_states: Mapping[str, line_models.LineState],
        mass_drained: Mapping[str, float],
        *,
        time_step: float,
    ) -> dict[str, line_models.LineState]:
        """
        Return every line state after propellant drains and pressurant replaces it.

        The internal energy is left as it was.

        Args:
            line_states: State of every line at the start of the step, keyed by line
                name.
            mass_drained: Propellant mass that leaves each tank over the step [kg],
                keyed by line name.
            time_step: Time increment [s].

        Returns:
            State of every line at the end of the step, keyed by line name.

        Raises:
            ValueError: If a pressurant tank cannot deliver the gas.
        """
        drained_states = {
            name: dataclasses.replace(
                state, fluid_mass=state.fluid_mass - mass_drained[name]
            )
            for name, state in line_states.items()
        }
        tanks = self.regulated_tanks
        for supply, names in self._get_line_names_per_supply():
            expansions = {
                name: tanks[name].get_ullage_expansion(
                    line_states[name],
                    mass_drained=mass_drained[name],
                    time_step=time_step,
                )
                for name in names
            }
            deliveries = regulated_tank_models.solve_pressurant_delivery(
                supply,
                mass_delivered=sum(line_states[name].pressurant_mass for name in names),
                expansions=expansions,
            )
            for name in names:
                drained_states[name] = dataclasses.replace(
                    drained_states[name],
                    pressurant_mass=(
                        line_states[name].pressurant_mass + deliveries[name].mass
                    ),
                    ullage_pressure=deliveries[name].ullage_pressure,
                )
        return drained_states

    def get_propellant_mass_properties(
        self, tank_states: Mapping[str, tank_models.TankFluidState]
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """
        Return the center of gravity and inertia of the propellant in every tank.

        Each line's fluid fills its tank state volume, from the aft end of its tank
        placement. A cycle whose tank boundaries move overrides this.

        Args:
            tank_states: Tank fluid state of every line, keyed by line name, from
                `get_tank_states`.

        Returns:
            The center of gravity [m] in the engine frame, measured from the nozzle
            exit with positive x pointing toward the injector, and the 3x3 inertia
            tensor about it [kg-m^2]. With no tank placed or every tank empty, the
            center of gravity is NaN and the inertia zero.
        """
        placements = {
            name: line.tank_placement
            for name, line in self.lines.items()
            if line.tank_placement is not None
        }
        if not placements:
            return np.full(3, np.nan), np.zeros((3, 3), dtype=np.float64)

        return self._combine_line_mass_properties(tank_states, placements)

    def _combine_line_mass_properties(
        self,
        tank_states: Mapping[str, tank_models.TankFluidState],
        placements: Mapping[str, line_models.TankPlacement],
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """Combine every line's fluid, each filling its volume from its placement."""
        line_mass_properties = [
            line.get_mass_properties(tank_states[name], placement=placements[name])
            for name, line in self.lines.items()
        ]
        return mechanics.get_combined_mass_properties(
            masses=[tank_states[name].fluid_mass for name in self.lines],
            centers_of_gravity=[
                center_of_gravity for center_of_gravity, _ in line_mass_properties
            ],
            moments_of_inertia=[
                moment_of_inertia for _, moment_of_inertia in line_mass_properties
            ],
        )

    def get_head_states(
        self, tank_states: Mapping[str, tank_models.TankFluidState]
    ) -> dict[str, fluid_state_models.FluidState]:
        """
        Return the state at the head of every line.

        Each state is the tank fluid at the pressure the cycle delivers to the line.
        A jacket acts after the line loss, so it is not taken here. A cycle that works
        on a propellant on the way, such as a pump, overrides this.

        Args:
            tank_states: Tank fluid state of every line, keyed by line name, from
                `get_tank_states`.

        Returns:
            Line head state of every line, keyed by line name.

        Raises:
            ValueError: If any line of the system has no tank state.
        """
        missing = [name for name in self.lines if name not in tank_states]
        if missing:
            raise ValueError(f"no tank state was given for {missing}")

        head_pressures = self.get_head_pressures(tank_states)
        return {
            name: fluid_state_models.FluidState(
                fluid_name=line.tank.fluid_name,
                pressure=head_pressures[name],
                temperature=tank_states[name].temperature,
                density=tank_states[name].density,
            )
            for name, line in self.lines.items()
        }

    def get_line_mass_flows(
        self,
        chamber_pressure: float,
        *,
        injector: injector_models.Injector,
        head_states: Mapping[str, fluid_state_models.FluidState],
        vapor_pressures: Mapping[str, float | None] | None = None,
    ) -> dict[str, float]:
        """
        Return the flow every line delivers through its injector element [kg/s].

        Each line is solved with its own line loss and jacket. A cycle whose head
        pressure changes with the flow, such as a pump, overrides this.

        Args:
            chamber_pressure: Chamber pressure [Pa].
            injector: Injector, with one element per line.
            head_states: Propellant state at the head of every line, keyed by
                line name.
            vapor_pressures: Result of `InjectorElement.get_vapor_pressure` of every
                line at its injector inlet temperature, keyed by line name. A line
                left out looks it up when needed.

        Returns:
            Mass flow rate of every line [kg/s], keyed by line name.

        Raises:
            ValueError: If any element of the injector has no line in the system
                or no head state.
        """
        missing_lines = [name for name in injector.elements if name not in self.lines]
        if missing_lines:
            raise ValueError(f"the feed system has no line for {missing_lines}")
        missing_heads = [name for name in injector.elements if name not in head_states]
        if missing_heads:
            raise ValueError(f"no head state was given for {missing_heads}")
        vapor_pressures = vapor_pressures or {}

        inlet_states = {
            name: self.lines[name].get_injector_inlet_state(
                head_states[name], line_loss=0.0
            )
            for name in injector.elements
        }
        # every inlet of a line shares one temperature, so one sweep serves it
        saturated_inlet_flux_maxima = {
            name: element.get_saturated_inlet_flux_maximum(
                fluid_name=inlet_states[name].fluid_name,
                temperature=self.lines[name].get_injector_inlet_temperature(
                    head_states[name].temperature
                ),
                chamber_pressure=chamber_pressure,
                vapor_pressure=vapor_pressures.get(name),
            )
            for name, element in injector.elements.items()
        }
        lossless_flows = injector.get_mass_flows(
            inlet_states=inlet_states,
            chamber_pressure=chamber_pressure,
            saturated_inlet_flux_maxima=saturated_inlet_flux_maxima,
            vapor_pressures=vapor_pressures,
        )
        return {
            name: _get_line_mass_flow(
                chamber_pressure,
                element=injector.elements[name],
                line=self.lines[name],
                head_state=head_states[name],
                lossless_flow=flow,
                saturated_inlet_flux_maximum=saturated_inlet_flux_maxima[name],
                vapor_pressure=vapor_pressures.get(name),
            )
            for name, flow in lossless_flows.items()
        }

    def get_zero_flow_inlet_pressures(
        self, head_states: Mapping[str, fluid_state_models.FluidState]
    ) -> dict[str, float]:
        """
        Return the injector inlet pressure of every line as its flow goes to zero.

        A line whose zero-flow inlet pressure is at or below the chamber pressure
        cannot feed.

        Args:
            head_states: Propellant state at the head of every line, keyed by
                line name.

        Returns:
            Head pressure less the line loss at zero flow and the jacket pressure drop
            [Pa], keyed by line name.

        Raises:
            ValueError: If the head states do not name exactly the lines of the
                system.
        """
        if set(head_states) != set(self.lines):
            raise ValueError(
                f"head states must name the lines {sorted(self.lines)}, "
                f"got {sorted(head_states)}"
            )

        return {
            name: head.pressure
            - self.lines[name].resistance.get_pressure_drop(0.0, head.density)
            - self.lines[name].jacket_pressure_drop
            for name, head in head_states.items()
        }

    def get_jacket_heat_pickups(
        self,
        mass_flows: Mapping[str, float],
        *,
        head_states: Mapping[str, fluid_state_models.FluidState],
    ) -> dict[str, float]:
        """
        Return the heat the coolant of every jacket absorbs [W].

        Args:
            mass_flows: Mass flow rate of every line [kg/s], keyed by line name.
            head_states: Propellant state at the head of every line, keyed by
                line name.

        Returns:
            Heat pickup [W], keyed by line name. Lines without a jacket are left out.

        Raises:
            ValueError: If the coolant of a line boils in its jacket.
        """
        return {
            name: line.get_jacket_heat_pickup(
                head_states[name], mass_flow=mass_flows[name]
            )
            for name, line in self.lines.items()
            if line.jacket is not None
        }

    def get_molar_enthalpy_gains(
        self, mass_flows: Mapping[str, float], *, heat_pickups: Mapping[str, float]
    ) -> dict[propellant_components.ComponentRole, float]:
        """
        Return the enthalpy the jackets add to the propellant of every role [J/mol].

        Lines that share a role mix, so the gain is averaged over their flow.

        Args:
            mass_flows: Mass flow rate of every line [kg/s], keyed by line name.
            heat_pickups: Heat pickup of every jacket [W], keyed by line name.

        Returns:
            Molar enthalpy gain [J/mol], keyed by role. Roles that take up no heat are
            left out.
        """
        gains = {}
        for role in propellant_components.ComponentRole:
            lines = self.get_lines_with_role(role)
            heat_pickup = sum(heat_pickups.get(line.name, 0.0) for line in lines)
            if heat_pickup == 0.0:
                continue
            import machwave.services.coolprop as coolprop_service

            molar_flow = sum(
                mass_flows[line.name]
                / coolprop_service.CoolPropService(
                    line.tank.fluid_name
                ).get_molar_mass()
                for line in lines
            )
            gains[role] = heat_pickup / molar_flow
        return gains

    @abstractmethod
    def get_head_pressures(
        self, tank_states: Mapping[str, tank_models.TankFluidState]
    ) -> dict[str, float]:
        """
        Compute the pressure delivered to the head of every line [Pa].

        The line resistance is not taken here.

        Args:
            tank_states: Tank fluid state of every line, keyed by line name, from
                `get_tank_states`.

        Returns:
            Line head pressure of every line [Pa], keyed by line name.
        """
        pass

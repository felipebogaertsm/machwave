"""Feed system state shared by every engine fed from propellant tanks."""

from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Callable, Mapping

import numpy as np
import numpy.typing as npt

import machwave.common.fluid_state as fluid_state_models
import machwave.models.feed_systems.base as feed_system_base
import machwave.models.feed_systems.lines as line_models
import machwave.models.feed_systems.pressurant as pressurant_models
import machwave.models.feed_systems.tank as tank_models
import machwave.models.thrust_chamber.injector as injector_models
import machwave.simulation.states as simulation_states

# far above the tolerance of the pressurant root find
_FULLY_OPEN_RELATIVE_TOLERANCE = 1e-7


def get_injector_mass_flows(
    chamber_pressure: float,
    *,
    feed_system: feed_system_base.FeedSystem,
    injector: injector_models.Injector,
    head_states: Mapping[str, fluid_state_models.FluidState],
    line_masses: Mapping[str, float],
    is_feeding: bool,
    time_step: float,
    vapor_pressures: Mapping[str, float | None] | None = None,
) -> dict[str, float]:
    """
    Injector flow on every line at the given chamber pressure [kg/s].

    The feed system solves each line with its own line loss and jacket. No line
    delivers more than the mass it has left over the timestep.

    Args:
        chamber_pressure: Chamber pressure [Pa].
        feed_system: Feed system that delivers every line.
        injector: Injector, with one element per line.
        head_states: Propellant state at the head of every line, keyed by
            line name.
        line_masses: Fluid mass left on every line [kg], keyed by line name.
        is_feeding: Whether the feed system is still delivering.
        time_step: Time increment [s].
        vapor_pressures: Result of `InjectorElement.get_vapor_pressure` of every
            line at its injector inlet temperature, keyed by line name. A line left
            out looks it up when needed.

    Returns:
        Mass flow rate of every line [kg/s], keyed by line name. Zero on every
        line once the feed system stops delivering.
    """
    if not is_feeding:
        return {name: 0.0 for name in head_states}

    flows = feed_system.get_line_mass_flows(
        chamber_pressure,
        injector=injector,
        head_states=head_states,
        vapor_pressures=vapor_pressures,
    )
    return {
        name: min(flow, line_masses[name] / time_step) for name, flow in flows.items()
    }


@dataclasses.dataclass(frozen=True, kw_only=True)
class FeedSystemStep:
    """
    Feed system over one timestep, with every mapping keyed by line name.

    Attributes:
        line_states: Line states at the start of the step.
        tank_states: Tank fluid states at the start of the step.
        fluid_masses: Fluid mass at the start of the step [kg].
        center_of_gravity: Center of gravity of the fluid in every tank, measured
            from the nozzle exit [m]. NaN with no tank placed or every tank empty.
        moment_of_inertia: Inertia tensor about that center of gravity [kg-m^2].
        tank_pressures: Pressure at the head of each line [Pa].
        tank_temperatures: Temperature at the head of each line [K].
        is_feeding: Whether the feed system delivers over the step.
        injector_flows: Mass flow rate of each line [kg/s] as a function of the
            chamber pressure [Pa].
        mass_flows: Mass flow rate of each line at the start of the step [kg/s].
        mass_consumed: Fluid mass each line delivers over the step [kg].
        jacket_heat_pickups: Heat the coolant of each jacket absorbs at the start of
            the step [W]. Lines without a jacket are left out.
    """

    line_states: dict[str, line_models.LineState]
    tank_states: dict[str, tank_models.TankFluidState]
    fluid_masses: dict[str, float]
    center_of_gravity: npt.NDArray[np.float64]
    moment_of_inertia: npt.NDArray[np.float64]
    tank_pressures: dict[str, float]
    tank_temperatures: dict[str, float]
    is_feeding: bool
    injector_flows: Callable[[float], dict[str, float]]
    mass_flows: dict[str, float]
    mass_consumed: dict[str, float]
    jacket_heat_pickups: dict[str, float]

    @property
    def propellant_mass(self) -> float:
        """Fluid mass in every tank at the start of the step [kg]."""
        return sum(self.fluid_masses.values())

    @property
    def is_last_feeding_step(self) -> bool:
        """Whether the feed has stopped or a line runs out within the step."""
        return not self.is_feeding or any(
            self.mass_consumed[name] >= fluid_mass
            for name, fluid_mass in self.fluid_masses.items()
        )

    def get_total_mass_flow(self, chamber_pressure: float) -> float:
        """Total mass flow rate of every line at the given chamber pressure [kg/s]."""
        return sum(self.injector_flows(chamber_pressure).values())


class FeedSystemState:
    """
    State of a feed system, with one series per propellant line.

    Each timestep, `evaluate` records the tanks and the line flows, then `advance`
    drains the tanks.
    """

    def __init__(
        self,
        *,
        feed_system: feed_system_base.FeedSystem,
        injector: injector_models.Injector,
    ) -> None:
        """
        Initialize the state with every tank as loaded.

        Args:
            feed_system: Feed system to track.
            injector: Injector, with one element per line.
        """
        self.feed_system = feed_system
        self.injector = injector
        self.lines: dict[str, line_models.PropellantLine] = feed_system.lines

        initial_states = {name: line.initial_state for name, line in self.lines.items()}
        self.fluid_mass_per_line: dict[str, simulation_states.SimulationStateArray] = {
            name: [state.fluid_mass] for name, state in initial_states.items()
        }

        # cumulative pressurant delivered to each tank [kg]
        self.pressurant_mass_per_line: dict[
            str, simulation_states.SimulationStateArray
        ] = {name: [0.0] for name in self.lines}
        # None while a tank has not drained and for one that pressurizes itself [Pa]
        self.ullage_pressure_per_line: dict[str, float | None] = {
            name: state.ullage_pressure for name, state in initial_states.items()
        }

        # Second state variable of a tank running an energy balance, which the
        # integrator carries beside the mass. An isothermal tank has none.
        self.internal_energy_per_line: dict[str, float | None] = {
            name: state.internal_energy for name, state in initial_states.items()
        }

        self.mass_flow_rate_per_line: dict[
            str, simulation_states.SimulationStateArray
        ] = {name: [] for name in self.lines}
        self.tank_pressure_per_line: dict[
            str, simulation_states.SimulationStateArray
        ] = {name: [] for name in self.lines}
        self.tank_temperature_per_line: dict[
            str, simulation_states.SimulationStateArray
        ] = {name: [] for name in self.lines}
        self.jacket_heat_pickup_per_line: dict[
            str, simulation_states.SimulationStateArray
        ] = {name: [] for name, line in self.lines.items() if line.jacket is not None}
        pressurant_tank_line_names = [
            name
            for name, tank in feed_system.regulated_tanks.items()
            if isinstance(tank.regulator.supply, pressurant_models.PressurantTank)
        ]
        self.pressurant_tank_pressure_per_line: dict[
            str, simulation_states.SimulationStateArray
        ] = {name: [] for name in pressurant_tank_line_names}
        self.pressurant_tank_temperature_per_line: dict[
            str, simulation_states.SimulationStateArray
        ] = {name: [] for name in pressurant_tank_line_names}
        self.regulation_end_time_per_line: dict[str, float] = {
            name: math.nan for name in feed_system.regulated_tanks
        }

    def evaluate(
        self,
        *,
        time: float,
        chamber_pressure: float,
        time_step: float,
        has_burnt_out: bool,
    ) -> FeedSystemStep:
        """
        Evaluate and record the tanks and the line flows at the start of a timestep.

        Args:
            time: Time at the start of the step [s].
            chamber_pressure: Chamber pressure at the start of the step [Pa].
            time_step: Time increment [s].
            has_burnt_out: Whether the burn has ended, which stops the feed.

        Returns:
            Feed system over the step.

        Raises:
            ValueError: If the coolant of a line boils in its jacket.
        """
        feed_system = self.feed_system
        fluid_masses = {
            name: series[-1] for name, series in self.fluid_mass_per_line.items()
        }
        line_states = {
            name: line_models.LineState(
                fluid_mass=fluid_masses[name],
                internal_energy=self.internal_energy_per_line[name],
                pressurant_mass=self.pressurant_mass_per_line[name][-1],
                ullage_pressure=self.ullage_pressure_per_line[name],
            )
            for name in self.lines
        }

        tank_states = feed_system.get_tank_states(line_states)

        center_of_gravity, moment_of_inertia = (
            feed_system.get_propellant_mass_properties(tank_states)
        )

        head_states = feed_system.get_head_states(tank_states)

        head_pressures = {name: head.pressure for name, head in head_states.items()}
        tank_temperatures = {
            name: head.temperature for name, head in head_states.items()
        }
        for name in self.lines:
            self.tank_pressure_per_line[name].append(head_pressures[name])
            self.tank_temperature_per_line[name].append(tank_temperatures[name])
        self._record_pressurization(time, line_states, tank_states)

        is_feeding = (
            not has_burnt_out
            and all(fluid_mass > 0 for fluid_mass in fluid_masses.values())
            and all(
                pressure > chamber_pressure
                for pressure in feed_system.get_zero_flow_inlet_pressures(
                    head_states
                ).values()
            )
        )
        # the head temperatures hold over the step, and so do the vapor pressures
        vapor_pressures = {
            name: element.get_vapor_pressure(
                fluid_name=head_states[name].fluid_name,
                temperature=self.lines[name].get_injector_inlet_temperature(
                    head_states[name].temperature
                ),
            )
            for name, element in self.injector.elements.items()
            if name in head_states
        }
        injector_flows = functools.partial(
            get_injector_mass_flows,
            feed_system=feed_system,
            injector=self.injector,
            head_states=head_states,
            line_masses=fluid_masses,
            is_feeding=is_feeding,
            time_step=time_step,
            vapor_pressures=vapor_pressures,
        )
        mass_flows = injector_flows(chamber_pressure)
        vapor_head_states = self._get_vapor_head_states(
            tank_states=tank_states,
            head_states=head_states,
            mass_flows=mass_flows,
            time_step=time_step,
        )
        if vapor_head_states:
            head_states = {**head_states, **vapor_head_states}
            injector_flows = functools.partial(injector_flows, head_states=head_states)
            mass_flows = injector_flows(chamber_pressure)
        for name, mass_flow in mass_flows.items():
            self.mass_flow_rate_per_line[name].append(mass_flow)
        jacket_heat_pickups = feed_system.get_jacket_heat_pickups(
            mass_flows, head_states=head_states
        )
        for name, heat_pickup in jacket_heat_pickups.items():
            self.jacket_heat_pickup_per_line[name].append(heat_pickup)

        return FeedSystemStep(
            line_states=line_states,
            tank_states=tank_states,
            fluid_masses=fluid_masses,
            center_of_gravity=center_of_gravity,
            moment_of_inertia=moment_of_inertia,
            tank_pressures=head_pressures,
            tank_temperatures=tank_temperatures,
            is_feeding=is_feeding,
            injector_flows=injector_flows,
            mass_flows=mass_flows,
            mass_consumed={
                name: min(flow * time_step, fluid_masses[name])
                for name, flow in mass_flows.items()
            },
            jacket_heat_pickups=jacket_heat_pickups,
        )

    def advance(self, step: FeedSystemStep, *, time_step: float) -> None:
        """
        Drain every tank by the mass its line delivers over the step.

        Args:
            step: Feed system over the step, from `evaluate`.
            time_step: Time increment [s].
        """
        new_line_states = self.feed_system.get_drained_line_states(
            step.line_states, step.mass_consumed, time_step=time_step
        )
        new_volumes = self.feed_system.get_tank_volumes(
            {name: state.fluid_mass for name, state in new_line_states.items()}
        )
        for name, line in self.lines.items():
            new_line_state = new_line_states[name]
            self.fluid_mass_per_line[name].append(new_line_state.fluid_mass)
            self.pressurant_mass_per_line[name].append(new_line_state.pressurant_mass)
            self.ullage_pressure_per_line[name] = new_line_state.ullage_pressure
            self.internal_energy_per_line[name] = self._drain_internal_energy(
                tank=line.tank,
                tank_state=step.tank_states[name],
                internal_energy=self.internal_energy_per_line[name],
                mass_drained=step.mass_consumed[name],
                swept_volume=new_volumes[name] - step.tank_states[name].volume,
            )

    def _record_pressurization(
        self,
        time: float,
        line_states: Mapping[str, line_models.LineState],
        tank_states: Mapping[str, tank_models.TankFluidState],
    ) -> None:
        """Record every pressurant tank and the time each regulator is fully open."""
        feed_system = self.feed_system
        supply_states = feed_system.get_pressurant_supply_states(line_states)
        for name in self.pressurant_tank_pressure_per_line:
            self.pressurant_tank_pressure_per_line[name].append(
                supply_states[name].pressure
            )
            self.pressurant_tank_temperature_per_line[name].append(
                supply_states[name].temperature
            )
        for name, supply_state in supply_states.items():
            fully_open_pressure = supply_state.pressure * (
                1.0 - _FULLY_OPEN_RELATIVE_TOLERANCE
            )
            if (
                math.isnan(self.regulation_end_time_per_line[name])
                and tank_states[name].pressure >= fully_open_pressure
            ):
                self.regulation_end_time_per_line[name] = time

    def _get_vapor_head_states(
        self,
        *,
        tank_states: Mapping[str, tank_models.TankFluidState],
        head_states: Mapping[str, fluid_state_models.FluidState],
        mass_flows: Mapping[str, float],
        time_step: float,
    ) -> dict[str, fluid_state_models.FluidState]:
        """
        Head states of the lines whose liquid runs out within the step.

        Such a line takes the tank vapor for the step. The check runs on every
        step, because a tank whose vapor condenses as it expands holds a little
        liquid again after each one.

        Args:
            tank_states: Tank fluid state of every line at the start of the step.
            head_states: Line head states at the liquid outlet, keyed by line
                name.
            mass_flows: Line flows from those head states [kg/s].
            time_step: Time increment [s].

        Returns:
            Head state at the tank vapor density of each line that switches to
            vapor, keyed by line name.
        """
        vapor_head_states = {}
        for name in self.lines:
            tank_state = tank_states[name]
            mass_drawn = mass_flows[name] * time_step
            if mass_drawn >= tank_state.fluid_mass:
                continue
            if tank_state.liquid_mass <= 0.0 or tank_state.liquid_mass >= mass_drawn:
                continue
            vapor_head_states[name] = dataclasses.replace(
                head_states[name], density=tank_state.vapor_density
            )
        return vapor_head_states

    @staticmethod
    def _drain_internal_energy(
        *,
        tank: tank_models.PropellantTank,
        tank_state: tank_models.TankFluidState,
        internal_energy: float | None,
        mass_drained: float,
        swept_volume: float,
    ) -> float | None:
        """
        Step the internal energy of a tank over one timestep [J].

        Takes out the enthalpy of the drained fluid and the boundary work of a
        moving tank wall, both evaluated at the start of the step.

        Args:
            tank: Tank of the line.
            tank_state: Tank fluid state at the start of the step.
            internal_energy: Internal energy at the start of the step [J].
            mass_drained: Mass drained over the step [kg].
            swept_volume: How much the volume the fluid fills grows over the step
                [m^3].

        Returns:
            The internal energy left in the tank [J], or None for an
            isothermal tank, which runs no energy balance.
        """
        if internal_energy is None or (mass_drained <= 0.0 and swept_volume == 0.0):
            return internal_energy

        outflow_specific_enthalpy = tank.get_outflow_specific_enthalpy(
            tank_state, mass_drained=mass_drained
        )
        boundary_work = tank_state.pressure * swept_volume
        return (
            internal_energy - mass_drained * outflow_specific_enthalpy - boundary_work
        )

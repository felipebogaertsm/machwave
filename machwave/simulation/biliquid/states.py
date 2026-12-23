from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Mapping
from typing import Callable

import numpy as np
import numpy.typing as npt

import machwave.common.fluid_state as fluid_state_models
import machwave.core.mass_balance as mass_balance
import machwave.core.solvers.rk4 as rk4
import machwave.models.feed_systems.base as feed_system_base
import machwave.models.feed_systems.lines as line_models
import machwave.models.feed_systems.pressurant as pressurant_models
import machwave.models.feed_systems.tank as tank_models
import machwave.models.motors as motors
import machwave.models.propellants.components as propellant_components
import machwave.models.propellants.properties as propellant_properties_models
import machwave.models.thrust_chamber.injector as injector_models
import machwave.simulation.biliquid.results as biliquid_results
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

    The feed system solves each line with its own line loss. No line delivers more
    than the mass it has left over the timestep.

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
            line at its head temperature, keyed by line name. A line left out looks
            it up when needed.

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


def get_total_injector_mass_flow(
    chamber_pressure: float,
    *,
    injector_flows: Callable[[float], Mapping[str, float]],
) -> float:
    """Total injector mass flow over every line at the given pressure [kg/s]."""
    return sum(injector_flows(chamber_pressure).values())


@dataclasses.dataclass(frozen=True, kw_only=True)
class BiliquidTimestepConditions(simulation_states.TimestepConditions):
    """Timestep conditions for a biliquid engine."""

    fluid_mass_per_line: dict[str, float]
    mass_flow_rate_per_line: dict[str, float]
    oxidizer_to_fuel_ratio: float
    tank_pressure_per_line: dict[str, float]
    tank_temperature_per_line: dict[str, float]


class BiliquidEngineState(simulation_states.MotorState):
    """State for a biliquid rocket engine."""

    motor: motors.BiliquidEngine
    result_class = biliquid_results.BiliquidSimulationResult

    def __init__(
        self,
        motor: motors.BiliquidEngine,
        igniter_pressure: float,
        external_pressure: float,
    ) -> None:
        """
        Initialize a biliquid engine state.

        Args:
            motor: Biliquid engine to track.
            igniter_pressure: Initial chamber pressure from the igniter [Pa].
            external_pressure: Ambient pressure [Pa].
        """
        super().__init__(
            motor=motor,
            igniter_pressure=igniter_pressure,
            external_pressure=external_pressure,
        )

        feed_system = motor.feed_system
        self.lines: dict[str, line_models.PropellantLine] = feed_system.lines
        self.oxidizer_line_names = tuple(
            line.name
            for line in feed_system.get_lines_with_role(
                propellant_components.ComponentRole.OXIDIZER
            )
        )
        self.fuel_line_names = tuple(
            line.name
            for line in feed_system.get_lines_with_role(
                propellant_components.ComponentRole.FUEL
            )
        )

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
        self.oxidizer_to_fuel_ratio: simulation_states.SimulationStateArray = []

        self.propellant_cog: list[npt.NDArray[np.float64]] = []
        self.propellant_moi: list[npt.NDArray[np.float64]] = []

    def _evaluate_propellant_properties(
        self,
        chamber_pressure: float,
        mixture_ratio: float | None,
    ) -> propellant_properties_models.ThermochemicalProperties:
        """Evaluate the propellant at the chamber pressure and mixture ratio."""
        return self.motor.propellant.evaluate(
            chamber_pressure=chamber_pressure,
            expansion_ratio=self.motor.thrust_chamber.nozzle.expansion_ratio,
            mixture_ratio=mixture_ratio,
        )

    def _get_mixture_ratio(self, mass_flows: Mapping[str, float]) -> float | None:
        """
        Total oxidizer flow over total fuel flow.

        None where the ratio has no meaning: a monoliquid, or an engine whose
        lines have stopped flowing.
        """
        oxidizer_flow = sum(mass_flows[name] for name in self.oxidizer_line_names)
        fuel_flow = sum(mass_flows[name] for name in self.fuel_line_names)

        if oxidizer_flow <= 0.0 or fuel_flow <= 0.0:
            return None

        return oxidizer_flow / fuel_flow

    def run_timestep(
        self,
        d_t: float,
        external_pressure: float,
    ) -> None:
        """
        Iterate the engine operation by calculating operational parameters.

        Args:
            d_t: Time increment [s].
            external_pressure: External pressure [Pa].
        """
        nozzle = self.motor.thrust_chamber.nozzle
        feed_system = self.motor.feed_system

        time = self.time[-1]
        chamber_pressure = self.chamber_pressure[-1]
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

        propellant_mass = sum(fluid_masses.values())
        self.propellant_mass.append(propellant_mass)

        tank_states = feed_system.get_tank_states(line_states)

        propellant_cog, propellant_moi = feed_system.get_propellant_mass_properties(
            tank_states
        )
        self.propellant_cog.append(propellant_cog)
        self.propellant_moi.append(propellant_moi)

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
            not self.end_burn
            and all(fluid_mass > 0 for fluid_mass in fluid_masses.values())
            and all(
                pressure > chamber_pressure
                for pressure in feed_system.get_zero_flow_inlet_pressures(
                    head_states
                ).values()
            )
        )
        injector = self.motor.thrust_chamber.injector
        # the head temperatures hold over the step, and so do the vapor pressures
        vapor_pressures = {
            name: element.get_vapor_pressure(
                fluid_name=head_states[name].fluid_name,
                temperature=head_states[name].temperature,
            )
            for name, element in injector.elements.items()
            if name in head_states
        }
        injector_flows = functools.partial(
            get_injector_mass_flows,
            feed_system=feed_system,
            injector=injector,
            head_states=head_states,
            line_masses=fluid_masses,
            is_feeding=is_feeding,
            time_step=d_t,
            vapor_pressures=vapor_pressures,
        )
        mass_flows = injector_flows(chamber_pressure)
        vapor_head_states = self._get_vapor_head_states(
            tank_states=tank_states,
            head_states=head_states,
            mass_flows=mass_flows,
            time_step=d_t,
        )
        if vapor_head_states:
            head_states = {**head_states, **vapor_head_states}
            injector_flows = functools.partial(injector_flows, head_states=head_states)
            mass_flows = injector_flows(chamber_pressure)
        for name, mass_flow in mass_flows.items():
            self.mass_flow_rate_per_line[name].append(mass_flow)

        mass_consumed = {
            name: min(flow * d_t, fluid_masses[name])
            for name, flow in mass_flows.items()
        }

        mixture_ratio = self._get_mixture_ratio(mass_flows)
        oxidizer_to_fuel_ratio = math.nan if mixture_ratio is None else mixture_ratio
        self.oxidizer_to_fuel_ratio.append(oxidizer_to_fuel_ratio)

        propellant_properties = self._evaluate_propellant_properties(
            chamber_pressure=chamber_pressure,
            mixture_ratio=mixture_ratio,
        )

        (
            effective_expansion_ratio,
            exit_pressure,
            ideal_momentum_term,
            ideal_pressure_term,
        ) = self._ideal_thrust_coefficient_terms(
            propellant_properties.k_exhaust, chamber_pressure, external_pressure
        )
        characteristic_velocity = self._record_characteristic_velocity(
            propellant_properties
        )

        timestep_conditions = BiliquidTimestepConditions(
            time=time,
            chamber_pressure=chamber_pressure,
            external_pressure=external_pressure,
            exit_pressure=exit_pressure,
            effective_expansion_ratio=effective_expansion_ratio,
            free_chamber_volume=(
                self.motor.thrust_chamber.combustion_chamber.internal_volume
            ),
            propellant_mass=propellant_mass,
            propellant_mass_flow_rate=sum(mass_flows.values()),
            nozzle=nozzle,
            propellant_properties=propellant_properties,
            fluid_mass_per_line=fluid_masses,
            mass_flow_rate_per_line=mass_flows,
            oxidizer_to_fuel_ratio=oxidizer_to_fuel_ratio,
            tank_pressure_per_line=head_pressures,
            tank_temperature_per_line=tank_temperatures,
        )
        self._apply_nozzle_losses(
            ideal_momentum_term,
            ideal_pressure_term,
            timestep_conditions,
            chamber_pressure,
        )

        if (
            not is_feeding
            or any(mass_consumed[name] >= fluid_masses[name] for name in self.lines)
        ) and not self.end_burn:
            self.end_burn = True
            self._burn_time = time + d_t

        if self._update_thrust_termination(
            time,
            chamber_pressure,
            external_pressure,
            propellant_properties.k_chamber,
        ):
            return

        new_time = time + d_t
        self.time.append(new_time)
        new_chamber_pressure, substep_count = rk4.integrate_scalar_ode(
            variable_name="chamber_pressure",
            initial_value=chamber_pressure,
            compute_derivatives=mass_balance.compute_chamber_pressure_mass_balance,
            interval=d_t,
            external_pressure=external_pressure,
            mass_flow_in=functools.partial(
                get_total_injector_mass_flow, injector_flows=injector_flows
            ),
            free_chamber_volume=self.motor.thrust_chamber.combustion_chamber.internal_volume,
            throat_area=nozzle.get_throat_area(),
            k=propellant_properties.k_chamber,
            R=propellant_properties.R_chamber,
            flame_temperature=propellant_properties.adiabatic_flame_temperature,
            characteristic_velocity=characteristic_velocity,
            nozzle_discharge_coefficient=nozzle.discharge_coefficient,
        )
        self.chamber_pressure.append(new_chamber_pressure)
        self.chamber_pressure_substep_count.append(substep_count)

        new_line_states = feed_system.get_drained_line_states(
            line_states, mass_consumed, time_step=d_t
        )
        new_volumes = feed_system.get_tank_volumes(
            {name: state.fluid_mass for name, state in new_line_states.items()}
        )
        for name, line in self.lines.items():
            new_line_state = new_line_states[name]
            self.fluid_mass_per_line[name].append(new_line_state.fluid_mass)
            self.pressurant_mass_per_line[name].append(new_line_state.pressurant_mass)
            self.ullage_pressure_per_line[name] = new_line_state.ullage_pressure
            self.internal_energy_per_line[name] = self._drain_internal_energy(
                tank=line.tank,
                tank_state=tank_states[name],
                internal_energy=self.internal_energy_per_line[name],
                mass_drained=mass_consumed[name],
                swept_volume=new_volumes[name] - tank_states[name].volume,
            )

    def _record_pressurization(
        self,
        time: float,
        line_states: Mapping[str, line_models.LineState],
        tank_states: Mapping[str, tank_models.TankFluidState],
    ) -> None:
        """Record every pressurant tank and the time each regulator is fully open."""
        feed_system = self.motor.feed_system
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

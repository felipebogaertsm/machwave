from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping

import numpy as np
import numpy.typing as npt

import machwave.core.mass_balance as mass_balance
import machwave.core.solvers.rk4 as rk4
import machwave.models.motors as motors
import machwave.models.propellants.components as propellant_components
import machwave.models.propellants.properties as propellant_properties_models
import machwave.simulation.biliquid.results as biliquid_results
import machwave.simulation.feed_system_state as feed_system_states
import machwave.simulation.states as simulation_states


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
        self.feed_system_state = feed_system_states.FeedSystemState(
            feed_system=feed_system, injector=motor.thrust_chamber.injector
        )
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

        self.oxidizer_to_fuel_ratio: simulation_states.SimulationStateArray = []

        self.propellant_cog: list[npt.NDArray[np.float64]] = []
        self.propellant_moi: list[npt.NDArray[np.float64]] = []

    def _evaluate_propellant_properties(
        self,
        chamber_pressure: float,
        mixture_ratio: float | None,
        enthalpy_gains: Mapping[propellant_components.ComponentRole, float],
    ) -> propellant_properties_models.ThermochemicalProperties:
        """
        Evaluate the propellant at the chamber pressure and mixture ratio.

        The gains [J/mol] are what the jackets add to each component.
        """
        propellant = self.motor.propellant.get_heated_propellant(enthalpy_gains)
        return propellant.evaluate(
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

        time = self.time[-1]
        chamber_pressure = self.chamber_pressure[-1]
        feed_system_step = self.feed_system_state.evaluate(
            time=time,
            chamber_pressure=chamber_pressure,
            time_step=d_t,
            has_burnt_out=self.end_burn,
        )
        propellant_mass = feed_system_step.propellant_mass
        self.propellant_mass.append(propellant_mass)
        self.propellant_cog.append(feed_system_step.center_of_gravity)
        self.propellant_moi.append(feed_system_step.moment_of_inertia)

        mass_flows = feed_system_step.mass_flows
        mixture_ratio = self._get_mixture_ratio(mass_flows)
        oxidizer_to_fuel_ratio = math.nan if mixture_ratio is None else mixture_ratio
        self.oxidizer_to_fuel_ratio.append(oxidizer_to_fuel_ratio)

        propellant_properties = self._evaluate_propellant_properties(
            chamber_pressure=chamber_pressure,
            mixture_ratio=mixture_ratio,
            enthalpy_gains=self.motor.feed_system.get_molar_enthalpy_gains(
                mass_flows, heat_pickups=feed_system_step.jacket_heat_pickups
            ),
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
            fluid_mass_per_line=feed_system_step.fluid_masses,
            mass_flow_rate_per_line=mass_flows,
            oxidizer_to_fuel_ratio=oxidizer_to_fuel_ratio,
            tank_pressure_per_line=feed_system_step.tank_pressures,
            tank_temperature_per_line=feed_system_step.tank_temperatures,
        )
        self._apply_nozzle_losses(
            ideal_momentum_term,
            ideal_pressure_term,
            timestep_conditions,
            chamber_pressure,
        )

        if feed_system_step.is_last_feeding_step and not self.end_burn:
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
            mass_flow_in=feed_system_step.get_total_mass_flow,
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

        self.feed_system_state.advance(feed_system_step, time_step=d_t)

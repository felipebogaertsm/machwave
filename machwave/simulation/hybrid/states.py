from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Callable

import numpy as np
import numpy.typing as npt

import machwave.core.mass_balance as mass_balance
import machwave.core.mechanics as mechanics
import machwave.core.solvers.rk4 as rk4
import machwave.models.motors as motors
import machwave.models.propellants as propellants
import machwave.models.propellants.properties as propellant_properties_models
import machwave.simulation.feed_system_state as feed_system_states
import machwave.simulation.hybrid.results as hybrid_results
import machwave.simulation.states as simulation_states


@dataclasses.dataclass(frozen=True, kw_only=True)
class PortFlow:
    """
    Flow through the grain port at one chamber pressure.

    The flows hold while the fluid lasts. The delivered ones are averaged over the
    step, which the fluid or the solid may not outlast.

    Attributes:
        fluid_mass_flow: Mass flow rate of the fluid [kg/s].
        fluid_mass_flux: Fluid mass flow over the port area [kg/(s-m^2)].
        regression_rate: Regression rate of the solid [m/s].
        solid_mass_flow: Mass flow rate off the port wall [kg/s].
        average_regression_rate: Regression rate averaged over the step [m/s].
        delivered_fluid_mass_flow: Fluid mass flow averaged over the step [kg/s].
        delivered_solid_mass_flow: Solid mass flow averaged over the step [kg/s].
        free_chamber_volume_rate: Growth rate of the port volume, averaged over the
            step [m^3/s].
    """

    fluid_mass_flow: float
    fluid_mass_flux: float
    regression_rate: float
    solid_mass_flow: float
    average_regression_rate: float
    delivered_fluid_mass_flow: float
    delivered_solid_mass_flow: float
    free_chamber_volume_rate: float

    @property
    def total_delivered_mass_flow(self) -> float:
        """Mass flow into the chamber, averaged over the step [kg/s]."""
        return self.delivered_fluid_mass_flow + self.delivered_solid_mass_flow


def get_port_flow(
    chamber_pressure: float,
    *,
    propellant: propellants.HybridPropellant,
    get_fluid_mass_flow: Callable[[float], float],
    port_area: float,
    burn_area: float,
    solid_density: float,
    fluid_mass: float,
    solid_mass: float,
    time_step: float,
) -> PortFlow:
    """
    Flow through the grain port at the given chamber pressure.

    Args:
        chamber_pressure: Chamber pressure [Pa].
        propellant: Hybrid propellant, which sets the regression rate.
        get_fluid_mass_flow: Callable mapping chamber pressure to the fluid mass flow
            rate while the fluid lasts [kg/s].
        port_area: Port area of the grain [m^2].
        burn_area: Burn area of the grain [m^2].
        solid_density: Density of the solid, voids included [kg/m^3].
        fluid_mass: Fluid mass left in the tank [kg].
        solid_mass: Solid mass left in the grain [kg].
        time_step: Time increment [s].

    Returns:
        Flow through the port.
    """
    fluid_mass_flow = get_fluid_mass_flow(chamber_pressure)
    fluid_mass_flux = fluid_mass_flow / port_area
    regression_rate = propellant.get_regression_rate(fluid_mass_flux)
    solid_mass_flow = solid_density * burn_area * regression_rate

    fluid_mass_flow_limit = fluid_mass / time_step
    feeding_fraction = (
        fluid_mass_flow_limit / fluid_mass_flow
        if fluid_mass_flow > fluid_mass_flow_limit
        else 1.0
    )
    average_regression_rate = regression_rate * feeding_fraction
    return PortFlow(
        fluid_mass_flow=fluid_mass_flow,
        fluid_mass_flux=fluid_mass_flux,
        regression_rate=regression_rate,
        solid_mass_flow=solid_mass_flow,
        average_regression_rate=average_regression_rate,
        delivered_fluid_mass_flow=fluid_mass_flow * feeding_fraction,
        delivered_solid_mass_flow=min(
            solid_mass_flow * feeding_fraction, solid_mass / time_step
        ),
        free_chamber_volume_rate=burn_area * average_regression_rate,
    )


@dataclasses.dataclass(frozen=True, kw_only=True)
class HybridTimestepConditions(simulation_states.TimestepConditions):
    """Timestep conditions for a hybrid motor."""

    fluid_mass_per_line: dict[str, float]
    mass_flow_rate_per_line: dict[str, float]
    oxidizer_to_fuel_ratio: float
    tank_pressure_per_line: dict[str, float]
    tank_temperature_per_line: dict[str, float]
    burn_area: float
    regression_rate: float
    fluid_mass_flux: float
    solid_mass: float
    solid_mass_flow_rate: float
    web_distance: float
    free_chamber_volume_rate: float


class HybridMotorState(simulation_states.MotorState):
    """
    State for a hybrid rocket motor.

    The burn ends once the fluid or the solid runs out. The gas left in the chamber
    then keeps the last mixture ratio that burned.
    """

    motor: motors.HybridMotor
    result_class = hybrid_results.HybridSimulationResult

    def __init__(
        self,
        motor: motors.HybridMotor,
        igniter_pressure: float,
        external_pressure: float,
    ) -> None:
        """
        Initialize a hybrid motor state.

        Args:
            motor: Hybrid motor to track.
            igniter_pressure: Initial chamber pressure from the igniter [Pa].
            external_pressure: Ambient pressure [Pa].
        """
        super().__init__(
            motor=motor,
            igniter_pressure=igniter_pressure,
            external_pressure=external_pressure,
        )

        self.feed_system_state = feed_system_states.FeedSystemState(
            feed_system=motor.feed_system, injector=motor.thrust_chamber.injector
        )
        # every segment is identical, so they share one density ratio
        self.solid_density = (
            motor.propellant.ideal_solid_density * motor.grain.segments[0].density_ratio
        )

        self.web: simulation_states.SimulationStateArray = [0.0]

        self.burn_area: simulation_states.SimulationStateArray = []
        self.regression_rate: simulation_states.SimulationStateArray = []
        self.solid_mass: simulation_states.SimulationStateArray = []
        self.solid_mass_flow_rate: simulation_states.SimulationStateArray = []
        self.fluid_mass_flux: simulation_states.SimulationStateArray = []
        self.is_fluid_mass_flux_out_of_range: list[bool] = []
        self.free_chamber_volume: simulation_states.SimulationStateArray = []
        self.free_chamber_volume_rate: simulation_states.SimulationStateArray = []
        self.oxidizer_to_fuel_ratio: simulation_states.SimulationStateArray = []
        self._last_mixture_ratio: float | None = None

        self.propellant_cog: list[npt.NDArray[np.float64]] = []
        self.propellant_moi: list[npt.NDArray[np.float64]] = []

    def _evaluate_propellant_properties(
        self,
        chamber_pressure: float,
        mixture_ratio: float,
    ) -> propellant_properties_models.ThermochemicalProperties:
        """Evaluate the propellant at the chamber pressure and mixture ratio."""
        return self.motor.propellant.evaluate(
            chamber_pressure=chamber_pressure,
            expansion_ratio=self.motor.thrust_chamber.nozzle.expansion_ratio,
            mixture_ratio=mixture_ratio,
        )

    def _get_mixture_ratio(self, port_flow: PortFlow) -> float | None:
        """
        Oxidizer flow over fuel flow while the grain burns.

        None once either has stopped. A step that runs out of fluid or solid burns at
        the full flows until then, so the ratio does not take the averaged ones.
        """
        fluid_flow = port_flow.fluid_mass_flow
        solid_flow = port_flow.solid_mass_flow
        if fluid_flow <= 0.0 or solid_flow <= 0.0:
            return None

        fluid_role = self.motor.propellant.fluid_component.role
        if fluid_role == propellants.ComponentRole.OXIDIZER:
            return fluid_flow / solid_flow
        return solid_flow / fluid_flow

    def _get_propellant_mass_properties(
        self,
        feed_system_step: feed_system_states.FeedSystemStep,
        *,
        web_distance: float,
        volume_per_segment: npt.NDArray[np.float64],
        solid_mass: float,
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """
        Combine the fluid in the tank with the solid in the grain.

        Args:
            feed_system_step: Feed system over the step.
            web_distance: Web distance traveled [m].
            volume_per_segment: Solid volume of every segment [m^3].
            solid_mass: Solid mass left in the grain [kg].

        Returns:
            The center of gravity [m] in the motor frame, measured from the nozzle
            exit, and the 3x3 inertia tensor about it [kg-m^2]. NaN and zero for the
            whole run if the tank is not placed.
        """
        if self.motor.feed_system.line.tank_placement is None:
            return np.full(3, np.nan), np.zeros((3, 3))

        fluid_center_of_gravity = feed_system_step.center_of_gravity
        fluid_moment_of_inertia = feed_system_step.moment_of_inertia
        if solid_mass <= 0.0:
            return fluid_center_of_gravity, fluid_moment_of_inertia

        grain = self.motor.grain
        grain_center_of_gravity = grain.get_center_of_gravity(
            web_distance=web_distance, volume_per_segment=volume_per_segment
        )
        grain_moment_of_inertia = grain.get_moment_of_inertia(
            ideal_density=self.motor.propellant.ideal_solid_density,
            web_distance=web_distance,
            volume_per_segment=volume_per_segment,
            center_of_gravity=grain_center_of_gravity,
        )
        # shifted after the parallel axis step, which needs the grain frame
        grain_center_of_gravity[0] += (
            self.motor.thrust_chamber.nozzle_exit_to_grain_port_distance
        )
        return mechanics.get_combined_mass_properties(
            masses=[feed_system_step.propellant_mass, solid_mass],
            centers_of_gravity=[fluid_center_of_gravity, grain_center_of_gravity],
            moments_of_inertia=[fluid_moment_of_inertia, grain_moment_of_inertia],
        )

    def run_timestep(
        self,
        d_t: float,
        external_pressure: float,
    ) -> None:
        """
        Iterate the motor operation by calculating operational parameters.

        Args:
            d_t: Time increment [s].
            external_pressure: External pressure [Pa].

        Raises:
            ValueError: If the fluid does not feed at ignition.
        """
        nozzle = self.motor.thrust_chamber.nozzle
        grain = self.motor.grain
        propellant = self.motor.propellant

        time = self.time[-1]
        web_distance = self.web[-1]
        chamber_pressure = self.chamber_pressure[-1]

        burn_area = grain.get_burn_area(web_distance)
        self.burn_area.append(burn_area)
        volume_per_segment = grain.get_propellant_volume_per_segment(web_distance)
        solid_volume = float(np.sum(volume_per_segment))
        solid_mass = solid_volume * self.solid_density
        self.solid_mass.append(solid_mass)
        free_chamber_volume = self.motor.get_free_chamber_volume(solid_volume)
        self.free_chamber_volume.append(free_chamber_volume)

        # checked before the feed, which stops with the grain
        if solid_mass <= 0.0 and not self.end_burn:
            self.end_burn = True
            self._burn_time = time

        feed_system_step = self.feed_system_state.evaluate(
            time=time,
            chamber_pressure=chamber_pressure,
            time_step=d_t,
            has_burnt_out=self.end_burn,
        )
        propellant_mass = feed_system_step.propellant_mass + solid_mass
        self.propellant_mass.append(propellant_mass)
        propellant_cog, propellant_moi = self._get_propellant_mass_properties(
            feed_system_step,
            web_distance=web_distance,
            volume_per_segment=volume_per_segment,
            solid_mass=solid_mass,
        )
        self.propellant_cog.append(propellant_cog)
        self.propellant_moi.append(propellant_moi)

        # the mass balance asks for the inflow and the volume growth at each stage
        get_flow = functools.lru_cache(maxsize=1)(
            functools.partial(
                get_port_flow,
                propellant=propellant,
                get_fluid_mass_flow=feed_system_step.get_full_mass_flow,
                port_area=grain.segments[0].get_minimum_port_area(web_distance),
                burn_area=burn_area,
                solid_density=self.solid_density,
                fluid_mass=feed_system_step.propellant_mass,
                solid_mass=solid_mass,
                time_step=d_t,
            )
        )
        port_flow = get_flow(chamber_pressure)
        fluid_mass_flux = port_flow.fluid_mass_flux
        solid_mass_flow = port_flow.delivered_solid_mass_flow
        self.fluid_mass_flux.append(fluid_mass_flux)
        self.is_fluid_mass_flux_out_of_range.append(
            fluid_mass_flux > 0.0
            and not propellant.is_fluid_mass_flux_in_range(fluid_mass_flux)
        )
        self.regression_rate.append(port_flow.regression_rate)
        self.solid_mass_flow_rate.append(solid_mass_flow)
        self.free_chamber_volume_rate.append(port_flow.free_chamber_volume_rate)

        mixture_ratio = self._get_mixture_ratio(port_flow)
        oxidizer_to_fuel_ratio = math.nan if mixture_ratio is None else mixture_ratio
        self.oxidizer_to_fuel_ratio.append(oxidizer_to_fuel_ratio)
        if mixture_ratio is not None:
            self._last_mixture_ratio = mixture_ratio
        if self._last_mixture_ratio is None:
            raise ValueError(
                f"line '{self.motor.feed_system.line.name}' does not feed at ignition: "
                f"head pressures are {feed_system_step.tank_pressures} Pa before the "
                f"line loss and the chamber pressure is {chamber_pressure} Pa"
            )

        propellant_properties = self._evaluate_propellant_properties(
            chamber_pressure=chamber_pressure,
            mixture_ratio=self._last_mixture_ratio,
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

        timestep_conditions = HybridTimestepConditions(
            time=time,
            chamber_pressure=chamber_pressure,
            external_pressure=external_pressure,
            exit_pressure=exit_pressure,
            effective_expansion_ratio=effective_expansion_ratio,
            free_chamber_volume=free_chamber_volume,
            propellant_mass=propellant_mass,
            propellant_mass_flow_rate=port_flow.total_delivered_mass_flow,
            nozzle=nozzle,
            propellant_properties=propellant_properties,
            fluid_mass_per_line=feed_system_step.fluid_masses,
            mass_flow_rate_per_line=feed_system_step.mass_flows,
            oxidizer_to_fuel_ratio=oxidizer_to_fuel_ratio,
            tank_pressure_per_line=feed_system_step.tank_pressures,
            tank_temperature_per_line=feed_system_step.tank_temperatures,
            burn_area=burn_area,
            regression_rate=port_flow.regression_rate,
            fluid_mass_flux=fluid_mass_flux,
            solid_mass=solid_mass,
            solid_mass_flow_rate=solid_mass_flow,
            web_distance=web_distance,
            free_chamber_volume_rate=port_flow.free_chamber_volume_rate,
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
        self.web.append(web_distance + port_flow.average_regression_rate * d_t)

        new_chamber_pressure, substep_count = rk4.integrate_scalar_ode(
            variable_name="chamber_pressure",
            initial_value=chamber_pressure,
            compute_derivatives=mass_balance.compute_chamber_pressure_mass_balance,
            interval=d_t,
            external_pressure=external_pressure,
            mass_flow_in=lambda pressure: get_flow(pressure).total_delivered_mass_flow,
            free_chamber_volume=free_chamber_volume,
            throat_area=nozzle.get_throat_area(),
            k=propellant_properties.k_chamber,
            R=propellant_properties.R_chamber,
            flame_temperature=propellant_properties.adiabatic_flame_temperature,
            characteristic_velocity=characteristic_velocity,
            nozzle_discharge_coefficient=nozzle.discharge_coefficient,
            free_chamber_volume_rate=lambda pressure: (
                get_flow(pressure).free_chamber_volume_rate
            ),
        )
        self.chamber_pressure.append(new_chamber_pressure)
        self.chamber_pressure_substep_count.append(substep_count)

        self.feed_system_state.advance(feed_system_step, time_step=d_t)

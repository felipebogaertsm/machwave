from __future__ import annotations

import dataclasses
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar, TypeAlias

import machwave.core.compressible_flow.isentropic as isentropic
import machwave.core.compressible_flow.nozzle as nozzle_core
import machwave.core.performance as performance
import machwave.models.motors as motors

if TYPE_CHECKING:
    import machwave.models.propellants.properties as propellant_properties_models
    import machwave.models.thrust_chamber as thrust_chamber_models
    import machwave.simulation.results as simulation_results

SimulationStateArray: TypeAlias = list[float]

TAIL_OFF_THRUST_FRACTION = 0.001


class MotorState(ABC):
    """Defines the states and iteration step for a motor operation."""

    result_class: ClassVar[type["simulation_results.SimulationResult"]]

    def __init__(
        self,
        motor: motors.Motor,
        igniter_pressure: float,
        external_pressure: float,
    ) -> None:
        """
        Initialize a motor state.

        Args:
            motor: Motor to track.
            igniter_pressure: Initial chamber pressure from the igniter [Pa].
            external_pressure: Ambient pressure [Pa].
        """
        self.motor = motor
        self.external_pressure = external_pressure

        self.time: SimulationStateArray = [0.0]
        self.chamber_pressure: SimulationStateArray = [igniter_pressure]
        self.chamber_pressure_substep_count: list[int] = []

        self.propellant_mass: SimulationStateArray = []
        self.exit_pressure: SimulationStateArray = []
        self.ideal_thrust_coefficient: SimulationStateArray = []
        self.thrust_coefficient: SimulationStateArray = []
        self.ideal_characteristic_velocity: SimulationStateArray = []
        self.characteristic_velocity: SimulationStateArray = []
        self.geometric_nozzle_throat_area: SimulationStateArray = []
        self.effective_nozzle_throat_area: SimulationStateArray = []
        self.thrust: SimulationStateArray = []
        self.peak_thrust: float = 0.0
        self.nozzle_efficiency: SimulationStateArray = []
        self.loss_fractions: dict[str, SimulationStateArray] = {
            name: [] for name in motor.nozzle_loss_model.component_names
        }

        self._thrust_time: float | None = None
        self._burn_time: float | None = None

        self.end_thrust: bool = False
        self.end_burn: bool = False

    @abstractmethod
    def run_timestep(self, *args, **kwargs) -> None:
        """Advance the per-step accumulators by one time increment."""

    def _ideal_thrust_coefficient_terms(
        self,
        k_exhaust: float,
        chamber_pressure: float,
        external_pressure: float,
    ) -> tuple[float, float, float, float]:
        """
        Resolve the separated exit conditions and ideal thrust coefficient terms.

        Appends the effective exit pressure and the ideal thrust coefficient for the
        timestep.

        Args:
            k_exhaust: Isentropic exponent at the nozzle exit.
            chamber_pressure: Chamber pressure [Pa].
            external_pressure: Ambient pressure [Pa].

        Returns:
            The effective expansion ratio, effective exit pressure [Pa], and the
            momentum and pressure terms of the ideal thrust coefficient.
        """
        nozzle = self.motor.thrust_chamber.nozzle
        effective_expansion_ratio, exit_pressure = (
            nozzle_core.get_separated_exit_conditions(
                k_exhaust,
                nozzle.expansion_ratio,
                chamber_pressure,
                external_pressure,
                nozzle.separation_pressure_ratio,
            )
        )
        self.exit_pressure.append(exit_pressure)

        ideal_momentum_term, ideal_pressure_term = (
            nozzle_core.get_ideal_thrust_coefficient_terms(
                chamber_pressure,
                exit_pressure,
                external_pressure,
                effective_expansion_ratio,
                k_exhaust,
            )
        )
        self.ideal_thrust_coefficient.append(ideal_momentum_term + ideal_pressure_term)
        return (
            effective_expansion_ratio,
            exit_pressure,
            ideal_momentum_term,
            ideal_pressure_term,
        )

    def _record_characteristic_velocity(
        self,
        propellant_properties: propellant_properties_models.ThermochemicalProperties,
    ) -> None:
        """
        Append the ideal and the real characteristic velocity for the timestep.

        Both are recorded on every step. The ideal value is a property of the chamber
        products, so it is defined even while the nozzle is not choked.

        Args:
            propellant_properties: Thermochemical properties at the chamber pressure.
        """
        ideal_characteristic_velocity = performance.get_ideal_characteristic_velocity(
            gas_constant=propellant_properties.R_chamber,
            adiabatic_flame_temperature=propellant_properties.adiabatic_flame_temperature,
            isentropic_exponent=propellant_properties.k_chamber,
        )
        self.ideal_characteristic_velocity.append(ideal_characteristic_velocity)
        self.characteristic_velocity.append(
            self.motor.characteristic_velocity_efficiency
            * ideal_characteristic_velocity
        )

    def _apply_nozzle_losses(
        self,
        ideal_momentum_term: float,
        ideal_pressure_term: float,
        timestep_conditions: TimestepConditions,
        chamber_pressure: float,
    ) -> None:
        """
        Derate the ideal thrust coefficient terms and record the loss outputs.

        Appends the realized nozzle efficiency, each component loss fraction, the
        corrected thrust coefficient, the geometric and effective nozzle throat areas,
        and the thrust for the timestep.

        Args:
            ideal_momentum_term: Momentum term of the ideal thrust coefficient.
            ideal_pressure_term: Pressure term of the ideal thrust coefficient.
            timestep_conditions: Engine conditions at a point in time.
            chamber_pressure: Chamber pressure [Pa].
        """
        nozzle = self.motor.thrust_chamber.nozzle
        loss_result = self.motor.nozzle_loss_model.evaluate(
            ideal_momentum_term, ideal_pressure_term, timestep_conditions
        )
        self.nozzle_efficiency.append(loss_result.nozzle_efficiency)
        for name, fraction in loss_result.loss_fractions.items():
            self.loss_fractions[name].append(fraction)

        thrust_coefficient = loss_result.momentum_term + loss_result.pressure_term
        self.thrust_coefficient.append(thrust_coefficient)
        geometric_nozzle_throat_area = nozzle.get_throat_area()
        effective_nozzle_throat_area = nozzle_core.get_effective_nozzle_throat_area(
            geometric_nozzle_throat_area, nozzle.discharge_coefficient
        )
        self.geometric_nozzle_throat_area.append(geometric_nozzle_throat_area)
        self.effective_nozzle_throat_area.append(effective_nozzle_throat_area)
        thrust = nozzle_core.get_thrust_from_thrust_coefficient(
            thrust_coefficient, chamber_pressure, effective_nozzle_throat_area
        )
        self.thrust.append(thrust)
        self.peak_thrust = max(self.peak_thrust, thrust)

    def _update_thrust_termination(
        self,
        time: float,
        chamber_pressure: float,
        external_pressure: float,
        k_chamber: float,
    ) -> bool:
        """
        Flag thrust termination once the nozzle un-chokes or the tail-off ends.

        Loss of choking never fires against a vacuum, where the nozzle stays choked
        for any chamber pressure, so a burnt out motor also terminates once its
        thrust decays to ``TAIL_OFF_THRUST_FRACTION`` of the peak.

        Args:
            time: Time at the start of the timestep [s].
            chamber_pressure: Chamber pressure [Pa].
            external_pressure: Ambient pressure [Pa].
            k_chamber: Isentropic exponent in the chamber.

        Returns:
            True if thrust has terminated on this timestep.
        """
        is_choked = isentropic.is_flow_choked(
            chamber_pressure,
            external_pressure,
            isentropic.get_critical_pressure_ratio(k_chamber),
        )
        has_tailed_off = (
            self.end_burn
            and self.thrust[-1] < TAIL_OFF_THRUST_FRACTION * self.peak_thrust
        )
        if is_choked and not has_tailed_off:
            return False

        self._thrust_time = time
        self.end_thrust = True
        return True

    def build_result(self) -> "simulation_results.SimulationResult":
        """Return a frozen ``SimulationResult`` snapshot of this state."""
        return self.result_class.from_state(self)

    @property
    def initial_propellant_mass(self) -> float:
        """Return the initial propellant mass [kg]."""
        return self.motor.initial_propellant_mass

    @property
    def thrust_time(self) -> float:
        """
        Return the thrust time [s].

        Raises:
            ValueError: If the simulation has not yet completed.
        """
        if self._thrust_time is None:
            raise ValueError("Thrust time has not been set, run the simulation.")
        return self._thrust_time

    @property
    def burn_time(self) -> float | None:
        """
        Return the burn time [s], or None if burnout was never reached.

        Only propellant depletion defines a burn time: a run whose thrust
        terminates with propellant remaining leaves it undefined.
        """
        return self._burn_time


@dataclasses.dataclass(frozen=True, kw_only=True)
class TimestepConditions:
    """
    Engine conditions at one simulation timestep, in SI units.

    Holds the scalar operating quantities every engine/motor type computes for the step,
    except the performance-related ones (thrust, thrust coefficient, nozzle efficiency).
    """

    time: float
    chamber_pressure: float
    external_pressure: float
    exit_pressure: float
    effective_expansion_ratio: float
    free_chamber_volume: float
    propellant_mass: float
    propellant_mass_flow_rate: float
    nozzle: thrust_chamber_models.Nozzle
    propellant_properties: propellant_properties_models.ThermochemicalProperties

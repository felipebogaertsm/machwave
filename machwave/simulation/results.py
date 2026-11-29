from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Generic, TypeAlias, TypeVar

import numpy as np
import numpy.typing as npt

import machwave.core.conversions as conversions
import machwave.core.performance as performance
import machwave.simulation.states as simulation_states

SimulationResultArray: TypeAlias = npt.NDArray[np.float64]

StateT = TypeVar("StateT", bound=simulation_states.MotorState)


@dataclass(frozen=True, kw_only=True)
class SimulationResult(ABC, Generic[StateT]):
    """Results of a finished internal ballistics simulation."""

    time: SimulationResultArray
    propellant_mass: SimulationResultArray
    chamber_pressure: SimulationResultArray
    # one entry per time step, so its length is len(time) - 1
    chamber_pressure_substep_count: npt.NDArray[np.int_] = field(
        metadata={"non_aligned": True}
    )
    exit_pressure: SimulationResultArray
    thrust_coefficient: SimulationResultArray
    ideal_thrust_coefficient: SimulationResultArray
    characteristic_velocity: SimulationResultArray
    ideal_characteristic_velocity: SimulationResultArray
    geometric_nozzle_throat_area: SimulationResultArray
    effective_nozzle_throat_area: SimulationResultArray
    thrust: SimulationResultArray
    nozzle_efficiency: SimulationResultArray
    loss_fractions: dict[str, SimulationResultArray]
    loss_labels: dict[str, str]
    # None when the run terminated with propellant remaining.
    burn_time: float | None
    thrust_time: float
    end_thrust: bool
    end_burn: bool
    initial_propellant_mass: float
    total_impulse: float
    specific_impulse: float

    @classmethod
    def from_state(cls, state: StateT) -> "SimulationResult":
        """Build a `SimulationResult` from a finished motor state."""
        return cls(
            **cls._collect_base_fields(state),
            **cls._collect_extra_fields(state),
        )

    @classmethod
    def _collect_base_fields(cls, state: StateT) -> dict[str, Any]:
        time = np.asarray(state.time)
        thrust = np.asarray(state.thrust)
        total_impulse = performance.get_total_impulse(thrust, time)
        propellant_mass = np.asarray(state.propellant_mass)
        initial_propellant_mass = state.motor.initial_propellant_mass
        return {
            "time": time,
            "propellant_mass": propellant_mass,
            "chamber_pressure": np.asarray(state.chamber_pressure),
            "chamber_pressure_substep_count": np.asarray(
                state.chamber_pressure_substep_count, dtype=np.int_
            ),
            "exit_pressure": np.asarray(state.exit_pressure),
            "thrust_coefficient": np.asarray(state.thrust_coefficient),
            "ideal_thrust_coefficient": np.asarray(state.ideal_thrust_coefficient),
            "characteristic_velocity": np.asarray(state.characteristic_velocity),
            "ideal_characteristic_velocity": np.asarray(
                state.ideal_characteristic_velocity
            ),
            "geometric_nozzle_throat_area": np.asarray(
                state.geometric_nozzle_throat_area
            ),
            "effective_nozzle_throat_area": np.asarray(
                state.effective_nozzle_throat_area
            ),
            "thrust": thrust,
            "nozzle_efficiency": np.asarray(state.nozzle_efficiency),
            "loss_fractions": {
                name: np.asarray(series)
                for name, series in state.loss_fractions.items()
            },
            "loss_labels": dict(state.motor.nozzle_loss_model.component_labels),
            "burn_time": state.burn_time,
            "thrust_time": state.thrust_time,
            "end_thrust": state.end_thrust,
            "end_burn": state.end_burn,
            "initial_propellant_mass": initial_propellant_mass,
            "total_impulse": total_impulse,
            "specific_impulse": performance.get_specific_impulse(
                total_impulse=total_impulse,
                expelled_propellant_mass=(
                    initial_propellant_mass - float(propellant_mass[-1])
                ),
            ),
        }

    @classmethod
    @abstractmethod
    def _collect_extra_fields(cls, state: StateT) -> dict[str, Any]:
        """Build constructor kwargs for fields specific to the subclass."""

    def report(self) -> str:
        """Return a human-readable report of the simulation result."""
        lines = ["", "INTERNAL BALLISTICS SIMULATION RESULTS", *self._report_body()]
        return "\n".join(lines) + "\n"

    @abstractmethod
    def _report_body(self) -> list[str]:
        """Return the lines of the subclass-specific portion of the report."""

    def _report_characteristic_velocity(self) -> list[str]:
        """Return the report lines for the average characteristic velocities."""
        return [
            "\nCHARACTERISTIC VELOCITY",
            "  Average real, ideal characteristic velocity: "
            f"{np.mean(self.characteristic_velocity):.3f}, "
            f"{np.mean(self.ideal_characteristic_velocity):.3f} m/s",
        ]

    def _report_nozzle_losses(self) -> list[str]:
        """Return the report lines for the throat areas, nozzle efficiency and losses."""
        geometric_throat_area = conversions.convert_square_meter_to_square_centimeter(
            float(np.mean(self.geometric_nozzle_throat_area))
        )
        effective_throat_area = conversions.convert_square_meter_to_square_centimeter(
            float(np.mean(self.effective_nozzle_throat_area))
        )
        return [
            "\nNOZZLE",
            f"  Average geometric throat area: {geometric_throat_area:.3f} cm^2",
            f"  Average effective throat area: {effective_throat_area:.3f} cm^2",
            f"  Average nozzle efficiency: {np.mean(self.nozzle_efficiency):.3%}",
            *(
                f"  Average {self.loss_labels[name]} fraction: {np.mean(series):.3%}"
                for name, series in self.loss_fractions.items()
            ),
        ]

    def _format_burn_time(self, decimals: int = 3) -> str:
        """Format the burn time for a report, or flag it as never reached."""
        if self.burn_time is None:
            return "not reached"
        return f"{self.burn_time:.{decimals}f} s"

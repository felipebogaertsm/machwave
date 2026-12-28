from __future__ import annotations

from dataclasses import dataclass
from typing import IO, TYPE_CHECKING, Any

import numpy as np
import numpy.typing as npt

import machwave.simulation.feed_system_results as feed_system_results
import machwave.simulation.results as simulation_results

if TYPE_CHECKING:
    import machwave.simulation.hybrid.states as hybrid_states


@dataclass(frozen=True, kw_only=True)
class HybridSimulationResult(
    feed_system_results.FeedSystemSimulationResult["hybrid_states.HybridMotorState"]
):
    """Simulation result for a hybrid motor run."""

    free_chamber_volume: simulation_results.SimulationResultArray
    free_chamber_volume_rate: simulation_results.SimulationResultArray
    web: simulation_results.SimulationResultArray
    burn_area: simulation_results.SimulationResultArray
    # while the fluid lasts, also in a step that empties the tank
    regression_rate: simulation_results.SimulationResultArray
    solid_mass: simulation_results.SimulationResultArray
    solid_mass_flow_rate: simulation_results.SimulationResultArray
    # averaged over the port while the fluid lasts, zero after the burn
    fluid_mass_flux: simulation_results.SimulationResultArray
    # outside the range of the regression rate coefficients, False after the burn
    is_fluid_mass_flux_out_of_range: npt.NDArray[np.bool_]

    @classmethod
    def _collect_extra_fields(
        cls, state: "hybrid_states.HybridMotorState"
    ) -> dict[str, Any]:
        return {
            **super()._collect_extra_fields(state),
            "free_chamber_volume": np.asarray(state.free_chamber_volume),
            "free_chamber_volume_rate": np.asarray(state.free_chamber_volume_rate),
            "web": np.asarray(state.web),
            "burn_area": np.asarray(state.burn_area),
            "regression_rate": np.asarray(state.regression_rate),
            "solid_mass": np.asarray(state.solid_mass),
            "solid_mass_flow_rate": np.asarray(state.solid_mass_flow_rate),
            "fluid_mass_flux": np.asarray(state.fluid_mass_flux),
            "is_fluid_mass_flux_out_of_range": np.asarray(
                state.is_fluid_mass_flux_out_of_range, dtype=np.bool_
            ),
        }

    def _report_body(self, file: IO) -> None:
        print("\nHYBRID MOTOR OPERATION RESULTS", file=file)
        self._report_operation(file)
        self._report_masses(
            file,
            {**self.final_fluid_mass_per_line, "grain": float(self.solid_mass[-1])},
        )

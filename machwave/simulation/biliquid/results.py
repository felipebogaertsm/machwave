from __future__ import annotations

from dataclasses import dataclass
from typing import IO, TYPE_CHECKING

import machwave.simulation.tank_fed_results as tank_fed_results

if TYPE_CHECKING:
    import machwave.simulation.biliquid.states as biliquid_states


@dataclass(frozen=True, kw_only=True)
class BiliquidSimulationResult(
    tank_fed_results.TankFedSimulationResult["biliquid_states.BiliquidEngineState"]
):
    """Simulation result for a biliquid engine run."""

    def _report_body(self, file: IO) -> None:
        print("\nBILIQUID ENGINE OPERATION RESULTS", file=file)
        self._report_operation(file)
        self._report_masses(file, self.final_fluid_mass_per_line)

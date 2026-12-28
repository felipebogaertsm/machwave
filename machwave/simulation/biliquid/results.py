from __future__ import annotations

from dataclasses import dataclass
from typing import IO, TYPE_CHECKING

import machwave.simulation.feed_system_results as feed_system_results

if TYPE_CHECKING:
    # ruff misses the quoted type argument below
    import machwave.simulation.biliquid.states as biliquid_states  # noqa: F401


@dataclass(frozen=True, kw_only=True)
class BiliquidSimulationResult(
    feed_system_results.FeedSystemSimulationResult[
        "biliquid_states.BiliquidEngineState"
    ]
):
    """Simulation result for a biliquid engine run."""

    def _report_body(self, file: IO) -> None:
        print("\nBILIQUID ENGINE OPERATION RESULTS", file=file)
        self._report_operation(file)
        self._report_masses(file, self.final_fluid_mass_per_line)

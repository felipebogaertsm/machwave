from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np

import machwave.core.conversions as conversions
import machwave.simulation.results as simulation_results

if TYPE_CHECKING:
    import machwave.simulation.biliquid.states as biliquid_states


@dataclass(frozen=True, kw_only=True)
class BiliquidSimulationResult(
    simulation_results.SimulationResult["biliquid_states.BiliquidEngineState"]
):
    """Simulation result for a biliquid engine run."""

    fluid_mass_per_line: dict[str, simulation_results.SimulationResultArray]
    # injector flow of each line [kg/s], zero once the feed has stopped
    mass_flow_rate_per_line: dict[str, simulation_results.SimulationResultArray]
    # NaN where either side has stopped flowing
    oxidizer_to_fuel_ratio: simulation_results.SimulationResultArray
    tank_pressure_per_line: dict[str, simulation_results.SimulationResultArray]
    # Flat for an isothermal tank, decaying for one running an energy balance.
    tank_temperature_per_line: dict[str, simulation_results.SimulationResultArray]
    final_fluid_mass_per_line: dict[str, float]

    @classmethod
    def _collect_extra_fields(
        cls, state: "biliquid_states.BiliquidEngineState"
    ) -> dict[str, Any]:
        fluid_mass_per_line = {
            name: np.asarray(series)
            for name, series in state.fluid_mass_per_line.items()
        }
        return {
            "fluid_mass_per_line": fluid_mass_per_line,
            "mass_flow_rate_per_line": {
                name: np.asarray(series)
                for name, series in state.mass_flow_rate_per_line.items()
            },
            "oxidizer_to_fuel_ratio": np.asarray(state.oxidizer_to_fuel_ratio),
            "tank_pressure_per_line": {
                name: np.asarray(series)
                for name, series in state.tank_pressure_per_line.items()
            },
            "tank_temperature_per_line": {
                name: np.asarray(series)
                for name, series in state.tank_temperature_per_line.items()
            },
            "final_fluid_mass_per_line": {
                name: float(series[-1]) for name, series in fluid_mass_per_line.items()
            },
        }

    def _report_body(self) -> list[str]:
        maximum_chamber_pressure = conversions.convert_pa_to_mpa(
            float(np.max(self.chamber_pressure))
        )
        mean_chamber_pressure = conversions.convert_pa_to_mpa(
            float(np.mean(self.chamber_pressure))
        )
        label_width = max(len(name) for name in self.final_fluid_mass_per_line)
        return [
            "\nBILIQUID ENGINE OPERATION RESULTS",
            f"Initial propellant mass: {self.propellant_mass[0]:.4f} kg",
            f"Burnout time: {self._format_burn_time(decimals=4)}",
            f"Thrust time: {self.thrust_time:.4f} s",
            "\nCHAMBER PRESSURE (MPa)",
            f"  Max: {maximum_chamber_pressure:.4f}",
            f"  Mean: {mean_chamber_pressure:.4f}",
            "\nTHRUST (N)",
            f"  Max: {np.max(self.thrust):.4f}",
            f"  Mean: {np.mean(self.thrust):.4f}",
            "\nIMPULSE AND I_SP",
            f"  Total impulse: {self.total_impulse:.4f} N-s",
            f"  Specific impulse: {self.specific_impulse:.4f} s",
            *self._report_characteristic_velocity(),
            *self._report_nozzle_losses(),
            "\nPROPELLANT REMAINING (kg)",
            *(
                f"  {name.capitalize() + ':':<{label_width + 1}} {mass:.4f}"
                for name, mass in self.final_fluid_mass_per_line.items()
            ),
        ]

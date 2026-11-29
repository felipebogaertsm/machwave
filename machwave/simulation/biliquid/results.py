from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np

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
        lines: list[str] = []
        lines.append("\nBILIQUID ENGINE OPERATION RESULTS")

        lines.append(f"Initial propellant mass: {self.propellant_mass[0]:.4f} kg")
        lines.append(f"Burnout time: {self._format_burn_time(decimals=4)}")
        lines.append(f"Thrust time: {self.thrust_time:.4f} s")

        lines.append("\nCHAMBER PRESSURE (MPa)")
        lines.append(f"  Max: {np.max(self.chamber_pressure) * 1e-6:.4f}")
        lines.append(f"  Mean: {np.mean(self.chamber_pressure) * 1e-6:.4f}")

        lines.append("\nTHRUST (N)")
        lines.append(f"  Max: {np.max(self.thrust):.4f}")
        lines.append(f"  Mean: {np.mean(self.thrust):.4f}")

        lines.append("\nIMPULSE AND I_SP")
        lines.append(f"  Total impulse: {self.total_impulse:.4f} N-s")
        lines.append(f"  Specific impulse: {self.specific_impulse:.4f} s")

        lines += self._report_characteristic_velocity()
        lines += self._report_nozzle_losses()

        lines.append("\nPROPELLANT REMAINING (kg)")
        label_width = max(len(name) for name in self.final_fluid_mass_per_line)
        for name, mass in self.final_fluid_mass_per_line.items():
            lines.append(f"  {name.capitalize() + ':':<{label_width + 1}} {mass:.4f}")
        return lines

"""Simulation result shared by every engine fed from propellant tanks."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import IO, TYPE_CHECKING, Any, TypeVar

import numpy as np

import machwave.simulation.results as simulation_results

if TYPE_CHECKING:
    import machwave.simulation.biliquid.states as biliquid_states
    import machwave.simulation.hybrid.states as hybrid_states
    import machwave.simulation.states as simulation_states

FeedSystemMotorStateT = TypeVar(
    "FeedSystemMotorStateT",
    bound="biliquid_states.BiliquidEngineState | hybrid_states.HybridMotorState",
)


def _get_series_arrays(
    series_per_line: Mapping[str, simulation_states.SimulationStateArray],
) -> dict[str, simulation_results.SimulationResultArray]:
    return {name: np.asarray(series) for name, series in series_per_line.items()}


@dataclass(frozen=True, kw_only=True)
class FeedSystemSimulationResult(
    simulation_results.SimulationResult[FeedSystemMotorStateT]
):
    """Results of a run whose propellant tanks feed at least one line."""

    fluid_mass_per_line: dict[str, simulation_results.SimulationResultArray]
    # cumulative pressurant delivered to each tank [kg], zero if self-pressurized
    pressurant_mass_per_line: dict[str, simulation_results.SimulationResultArray]
    # gas left in the pressurant tank behind each line, which holds no propellant.
    # lines that share one repeat it, and lines without one are left out
    pressurant_tank_pressure_per_line: dict[
        str, simulation_results.SimulationResultArray
    ]
    pressurant_tank_temperature_per_line: dict[
        str, simulation_results.SimulationResultArray
    ]
    # first time each regulator is fully open, with its tank at the supply pressure [s],
    # NaN if it never is
    regulation_end_time_per_line: dict[str, float]
    # injector flow of each line [kg/s], zero once the feed has stopped
    mass_flow_rate_per_line: dict[str, simulation_results.SimulationResultArray]
    # heat the coolant of each jacket absorbs [W], zero once the feed has stopped.
    # lines without a jacket are left out
    jacket_heat_pickup_per_line: dict[str, simulation_results.SimulationResultArray]
    # NaN where either side has stopped flowing
    oxidizer_to_fuel_ratio: simulation_results.SimulationResultArray
    # propellant tanks
    tank_pressure_per_line: dict[str, simulation_results.SimulationResultArray]
    # Flat for an isothermal tank, decaying for one running an energy balance.
    tank_temperature_per_line: dict[str, simulation_results.SimulationResultArray]
    # propellant_cog is measured from the nozzle exit, positive toward the injector.
    propellant_cog: simulation_results.SimulationResultArray
    propellant_moi: simulation_results.SimulationResultArray
    final_fluid_mass_per_line: dict[str, float]

    @classmethod
    def _collect_extra_fields(cls, state: FeedSystemMotorStateT) -> dict[str, Any]:
        feed_system_state = state.feed_system_state
        fluid_mass_per_line = _get_series_arrays(feed_system_state.fluid_mass_per_line)
        return {
            "fluid_mass_per_line": fluid_mass_per_line,
            "pressurant_mass_per_line": _get_series_arrays(
                feed_system_state.pressurant_mass_per_line
            ),
            "pressurant_tank_pressure_per_line": _get_series_arrays(
                feed_system_state.pressurant_tank_pressure_per_line
            ),
            "pressurant_tank_temperature_per_line": _get_series_arrays(
                feed_system_state.pressurant_tank_temperature_per_line
            ),
            "regulation_end_time_per_line": dict(
                feed_system_state.regulation_end_time_per_line
            ),
            "mass_flow_rate_per_line": _get_series_arrays(
                feed_system_state.mass_flow_rate_per_line
            ),
            "jacket_heat_pickup_per_line": _get_series_arrays(
                feed_system_state.jacket_heat_pickup_per_line
            ),
            "oxidizer_to_fuel_ratio": np.asarray(state.oxidizer_to_fuel_ratio),
            "tank_pressure_per_line": _get_series_arrays(
                feed_system_state.tank_pressure_per_line
            ),
            "tank_temperature_per_line": _get_series_arrays(
                feed_system_state.tank_temperature_per_line
            ),
            "propellant_cog": np.stack(
                [
                    np.asarray(center_of_gravity)
                    for center_of_gravity in state.propellant_cog
                ]
            ),
            "propellant_moi": np.stack(
                [
                    np.asarray(moment_of_inertia)
                    for moment_of_inertia in state.propellant_moi
                ]
            ),
            "final_fluid_mass_per_line": {
                name: float(series[-1]) for name, series in fluid_mass_per_line.items()
            },
        }

    def _report_operation(self, file: IO) -> None:
        """Print the times, chamber pressure, thrust, impulse and nozzle losses."""
        print(f"Initial propellant mass: {self.propellant_mass[0]:.4f} kg", file=file)
        print(f"Burnout time: {self._format_burn_time(decimals=4)}", file=file)
        print(f"Thrust time: {self.thrust_time:.4f} s", file=file)

        print("\nCHAMBER PRESSURE (MPa)", file=file)
        print(f"  Max: {np.max(self.chamber_pressure) * 1e-6:.4f}", file=file)
        print(f"  Mean: {np.mean(self.chamber_pressure) * 1e-6:.4f}", file=file)

        print("\nTHRUST (N)", file=file)
        print(f"  Max: {np.max(self.thrust):.4f}", file=file)
        print(f"  Mean: {np.mean(self.thrust):.4f}", file=file)

        print("\nIMPULSE AND I_SP", file=file)
        print(f"  Total impulse: {self.total_impulse:.4f} N-s", file=file)
        print(f"  Specific impulse: {self.specific_impulse:.4f} s", file=file)

        self._report_nozzle_losses(file)

    def _report_masses(self, file: IO, final_masses: Mapping[str, float]) -> None:
        """
        Print the propellant left and the pressurant each tank took.

        Args:
            file: Stream to print to.
            final_masses: Propellant mass left at the end of the run [kg], keyed by
                the name to print.
        """
        print("\nPROPELLANT REMAINING (kg)", file=file)
        label_width = max(len(name) for name in final_masses)
        for name, mass in final_masses.items():
            print(
                f"  {name.capitalize() + ':':<{label_width + 1}} {mass:.4f}", file=file
            )

        pressurant_masses = {
            name: series[-1]
            for name, series in self.pressurant_mass_per_line.items()
            if series[-1] > 0.0
        }
        if pressurant_masses:
            print("\nPRESSURANT USED (kg)", file=file)
        for name, mass in pressurant_masses.items():
            print(
                f"  {name.capitalize() + ':':<{label_width + 1}} {mass:.4f}", file=file
            )

        if self.pressurant_tank_pressure_per_line:
            print("\nEND OF REGULATION (s)", file=file)
        for name in self.pressurant_tank_pressure_per_line:
            end_time = self.regulation_end_time_per_line[name]
            description = (
                "held for the whole run" if np.isnan(end_time) else f"{end_time:.4f}"
            )
            print(
                f"  {name.capitalize() + ':':<{label_width + 1}} {description}",
                file=file,
            )

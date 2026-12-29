from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import IO, TYPE_CHECKING, Any

import numpy as np

import machwave.core.conversions as conversions
import machwave.core.erosive_burning as erosive_burning
import machwave.simulation.results as simulation_results

if TYPE_CHECKING:
    import machwave.simulation.solid.states as solid_states

# points at the caller of InternalBallisticsSimulation.run
_RUN_CALLER_STACK_LEVEL = 6

_EROSIVE_BURNING_CONSEQUENCE = (
    "The simulation ignores erosive burning, so the peak chamber pressure may be "
    "higher."
)


def _warn_above_mass_flux_limit(
    aft_mass_flux: simulation_results.SimulationResultArray,
    chamber_pressure: simulation_results.SimulationResultArray,
) -> None:
    """Warn for the segment and instant that most exceed the mass flux limit."""
    limit = erosive_burning.get_non_erosive_mass_flux_limit(chamber_pressure)
    limit_ratio = aft_mass_flux / limit[:, np.newaxis]
    time_index, segment_index = np.unravel_index(
        np.argmax(limit_ratio), limit_ratio.shape
    )
    if limit_ratio[time_index, segment_index] > 1.0:
        warnings.warn(
            f"Mass flux in grain segment {segment_index + 1} reaches "
            f"{aft_mass_flux[time_index, segment_index]:.0f} kg/(s-m^2), above the "
            f"non-erosive limit of {limit[time_index]:.0f} kg/(s-m^2). "
            f"{_EROSIVE_BURNING_CONSEQUENCE}",
            stacklevel=_RUN_CALLER_STACK_LEVEL,
        )


def _warn_below_port_to_throat_area_ratio_limit(
    initial_port_area: float, throat_area: float
) -> None:
    """Warn if the initial port area is too small for the throat area."""
    area_ratio = initial_port_area / throat_area
    limit = erosive_burning.MIN_NON_EROSIVE_PORT_TO_THROAT_AREA_RATIO
    if area_ratio < limit:
        warnings.warn(
            f"Initial port-to-throat area ratio of {area_ratio:.2f} is below the "
            f"non-erosive limit of {limit}. {_EROSIVE_BURNING_CONSEQUENCE}",
            stacklevel=_RUN_CALLER_STACK_LEVEL,
        )


@dataclass(frozen=True, kw_only=True)
class SolidSimulationResult(
    simulation_results.SimulationResult["solid_states.SolidMotorState"]
):
    """Simulation result for a solid motor run."""

    free_chamber_volume: simulation_results.SimulationResultArray
    free_chamber_volume_rate: simulation_results.SimulationResultArray
    web: simulation_results.SimulationResultArray
    burn_area: simulation_results.SimulationResultArray
    propellant_volume: simulation_results.SimulationResultArray
    burn_area_per_segment: simulation_results.SimulationResultArray
    propellant_volume_per_segment: simulation_results.SimulationResultArray
    propellant_mass_per_segment: simulation_results.SimulationResultArray
    burn_rate: simulation_results.SimulationResultArray
    # propellant_cog is measured from the nozzle exit, positive toward the bulkhead.
    propellant_cog: simulation_results.SimulationResultArray
    propellant_moi: simulation_results.SimulationResultArray
    # klemmung is filtered to burn_area > 0, so its length is < len(time).
    klemmung: simulation_results.SimulationResultArray = field(
        metadata={"non_aligned": True}
    )
    # grain_mass_flux is shaped [segment_count, time_count]; axis 0 is segments.
    grain_mass_flux: simulation_results.SimulationResultArray = field(
        metadata={"non_aligned": True}
    )
    initial_to_final_klemmung_ratio: float
    volumetric_efficiency: float
    burn_profile: str
    max_mass_flux: float

    @classmethod
    def _collect_extra_fields(
        cls, state: "solid_states.SolidMotorState"
    ) -> dict[str, Any]:
        motor = state.motor
        nozzle = motor.thrust_chamber.nozzle
        chamber_volume = motor.thrust_chamber.combustion_chamber.internal_volume

        burn_area = np.asarray(state.burn_area)
        propellant_volume = np.asarray(state.propellant_volume)
        burn_rate = np.asarray(state.burn_rate)
        web = np.asarray(state.web)

        klemmung = cls._get_klemmung(burn_area, nozzle.get_throat_area())
        grain_mass_flux = motor.grain.get_mass_flux_per_segment(
            burn_rate, motor.propellant.ideal_density, web
        )
        # each segment passes the flow of every segment forward of it
        aft_mass_flow = np.cumsum(np.stack(state.grain_segment_mass_flow), axis=1)
        aft_port_area = np.asarray(
            [
                [
                    segment.get_aft_port_area(distance)
                    for segment in motor.grain.segments
                ]
                for distance in state.web
            ]
        )
        _warn_above_mass_flux_limit(
            aft_mass_flow / aft_port_area, np.asarray(state.chamber_pressure)
        )
        _warn_below_port_to_throat_area_ratio_limit(
            aft_port_area[0, -1], nozzle.get_throat_area()
        )

        return {
            "free_chamber_volume": np.asarray(state.free_chamber_volume),
            "free_chamber_volume_rate": np.asarray(state.free_chamber_volume_rate),
            "web": web,
            "burn_area": burn_area,
            "propellant_volume": propellant_volume,
            "burn_area_per_segment": np.stack(state.burn_area_per_segment),
            "propellant_volume_per_segment": np.stack(
                state.propellant_volume_per_segment
            ),
            "propellant_mass_per_segment": np.stack(state.propellant_mass_per_segment),
            "burn_rate": burn_rate,
            "propellant_cog": np.stack(
                [np.asarray(cog) for cog in state.propellant_cog]
            ),
            "propellant_moi": np.stack(
                [np.asarray(moi) for moi in state.propellant_moi]
            ),
            "klemmung": klemmung,
            "grain_mass_flux": grain_mass_flux,
            "initial_to_final_klemmung_ratio": float(klemmung[0] / klemmung[-1]),
            "volumetric_efficiency": cls._get_volumetric_efficiency(
                propellant_volume[0], chamber_volume
            ),
            "burn_profile": cls._classify_burn_profile(klemmung),
            "max_mass_flux": float(np.max(grain_mass_flux)),
        }

    @staticmethod
    def _get_klemmung(
        burn_area: simulation_results.SimulationResultArray, throat_area: float
    ) -> simulation_results.SimulationResultArray:
        """
        Return Klemmung (Kn) over non-zero burn-area samples.

        Returns Kn values where burn area is positive; length is at most
        `len(burn_area)`.
        """
        return burn_area[burn_area > 0] / throat_area

    @staticmethod
    def _classify_burn_profile(
        klemmung: simulation_results.SimulationResultArray, deviancy: float = 0.02
    ) -> str:
        """
        Classify a burn profile as "regressive", "progressive", or "neutral".

        Args:
            klemmung: Klemmung samples.
            deviancy: Fractional threshold around 1.0 for the initial-to-final
                ratio that delimits the neutral band.
        """
        ratio = float(klemmung[0] / klemmung[-1])
        if ratio > 1 + deviancy:
            return "regressive"
        if ratio < 1 - deviancy:
            return "progressive"
        return "neutral"

    @staticmethod
    def _get_volumetric_efficiency(
        initial_propellant_volume: float, internal_chamber_volume: float
    ) -> float:
        """Fraction of the chamber initially occupied by propellant."""
        return float(initial_propellant_volume / internal_chamber_volume)

    def _report_body(self, file: IO) -> None:
        print("\nBURN REGRESSION", file=file)
        if self.propellant_mass[0] > 1:
            print(
                f" Propellant initial mass {self.propellant_mass[0]:.3f} kg", file=file
            )
        else:
            print(
                f" Propellant initial mass {self.propellant_mass[0] * 1e3:.3f} g",
                file=file,
            )
        print(
            f" Initial propellant volume: {self.propellant_volume[0] * 1e6:.3f} cm^3",
            file=file,
        )
        print(f" Initial burn area: {self.burn_area[0] * 1e4:.3f} cm^2", file=file)
        print(
            f" Peak burn area: {float(np.max(self.burn_area)) * 1e4:.3f} cm^2",
            file=file,
        )
        print(" Mean Kn: %.2f" % np.mean(self.klemmung), file=file)
        print(" Max Kn: %.2f" % np.max(self.klemmung), file=file)
        print(
            f" Initial to final Kn ratio: {self.initial_to_final_klemmung_ratio:.3f}",
            file=file,
        )
        print(f" Volumetric efficiency: {self.volumetric_efficiency:.3%}", file=file)
        print(" Burn profile: " + self.burn_profile, file=file)
        print(
            f" Max initial mass flux: {self.max_mass_flux:.3f} kg/s-m-m or "
            f"{conversions.convert_mass_flux_metric_to_imperial(self.max_mass_flux):.3f} "
            "lb/s-in-in",
            file=file,
        )

        print("\nCHAMBER PRESSURE", file=file)
        print(
            f" Maximum, average chamber pressure: {np.max(self.chamber_pressure) * 1e-6:.3f}, "
            f"{np.mean(self.chamber_pressure) * 1e-6:.3f} MPa",
            file=file,
        )

        print("\nTHRUST AND IMPULSE", file=file)
        print(
            f" Maximum, average thrust: {np.max(self.thrust):.3f}, {np.mean(self.thrust):.3f} N",
            file=file,
        )
        print(
            f" Total, specific impulses: {self.total_impulse:.3f} N-s, {self.specific_impulse:.3f} s",
            file=file,
        )
        print(
            f" Burnout time: {self._format_burn_time()}, "
            f"thrust time: {self.thrust_time:.3f} s",
            file=file,
        )

        self._report_nozzle_losses(file)

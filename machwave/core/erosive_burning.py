"""
Design limits for a solid propellant grain to burn without erosion.

References:
    Rogers, C. E. (2005, January). Erosive Burning Design Criteria for High Power and
    Experimental/Amateur Solid Rocket Motors. High Power Rocketry. Non-erosive design
    criteria for core mass flux and core Mach number.
"""

import numpy as np
import numpy.typing as npt

import machwave.core.conversions as conversions

# port Mach number of 0.50 at the aft end, ratio of specific heats of 1.2
MIN_NON_EROSIVE_PORT_TO_THROAT_AREA_RATIO = 1.36

_LIMIT_CHAMBER_PRESSURES = [
    conversions.convert_psi_to_pa(pressure) for pressure in (400, 600, 800, 1400)
]
_MASS_FLUX_LIMITS = [
    conversions.convert_mass_flux_imperial_to_metric(mass_flux)
    for mass_flux in (1.0, 1.0, 1.75, 2.0)
]


def get_non_erosive_mass_flux_limit(
    chamber_pressure: npt.NDArray[np.float64],
) -> npt.NDArray[np.float64]:
    """
    Get the port mass flux above which erosive burning is likely.

    The limit is interpolated linearly between the published chamber pressures,
    2.8 to 9.7 MPa, and held constant outside them. It comes from tests of a few
    composite propellants, so it is a guideline for any other propellant.

    Args:
        chamber_pressure: Chamber pressure samples [Pa].

    Returns:
        Mass flux limit at each chamber pressure [kg/(s-m^2)].
    """
    return np.interp(chamber_pressure, _LIMIT_CHAMBER_PRESSURES, _MASS_FLUX_LIMITS)

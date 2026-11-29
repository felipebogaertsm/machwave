"""Performance metrics and calculations."""

import numpy as np
import numpy.typing as npt
import scipy.constants

import machwave.core.compressible_flow.isentropic as isentropic


def get_ideal_characteristic_velocity(
    gas_constant: float,
    adiabatic_flame_temperature: float,
    isentropic_exponent: float,
) -> float:
    """
    Get the ideal characteristic velocity of the combustion products.

    It is a property of the propellant at the chamber conditions. The ratio of chamber
    pressure times throat area to nozzle mass flow equals it only while the throat is
    choked.

    Args:
        gas_constant: Specific gas constant of the chamber products [J/(kg-K)].
        adiabatic_flame_temperature: Adiabatic flame temperature [K].
        isentropic_exponent: Isentropic exponent of the chamber products.

    Returns:
        Ideal characteristic velocity [m/s].

    References:
        Sutton, G. P., & Biblarz, O. (2001). Rocket Propulsion Elements (7th ed.).
        Wiley. Eq. 3-32.
    """
    return (gas_constant * adiabatic_flame_temperature) ** 0.5 / (
        isentropic.get_choked_flow_function(isentropic_exponent)
    )


def get_total_impulse(
    thrust: npt.NDArray[np.float64],
    time: npt.NDArray[np.float64],
) -> float:
    """
    Get total impulse by trapezoidal integration of the thrust curve.

    Args:
        thrust: Thrust samples [N].
        time: Time samples [s] matching the thrust samples.

    Returns:
        Total impulse [N-s].
    """
    return float(np.trapezoid(thrust, time))


def get_specific_impulse(
    total_impulse: float, expelled_propellant_mass: float
) -> float:
    """
    Get specific impulse.

    Args:
        total_impulse: Total impulse [N-s].
        expelled_propellant_mass: Propellant mass expelled over the run [kg].

    Returns:
        Specific impulse [s], or NaN if no propellant was expelled.
    """
    if expelled_propellant_mass <= 0.0:
        return np.nan
    return total_impulse / expelled_propellant_mass / scipy.constants.g

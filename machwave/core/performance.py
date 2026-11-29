"""Performance parameters: characteristic velocity, total and specific impulse."""

import numpy as np
import numpy.typing as npt
import scipy.constants

import machwave.core.compressible_flow.isentropic as isentropic


def get_ideal_characteristic_velocity(
    gas_constant: float,
    flame_temperature: float,
    isentropic_exponent: float,
) -> float:
    """
    Get the ideal characteristic velocity.

    Args:
        gas_constant: Specific gas constant of the chamber gas, positive [J/(kg-K)].
        flame_temperature: Chamber stagnation temperature, positive [K].
        isentropic_exponent: Isentropic exponent of the gas, greater than 1.

    Returns:
        Ideal characteristic velocity [m/s].

    Raises:
        ValueError: If the gas constant or the temperature is not positive, or if
            the isentropic exponent is not greater than 1.

    References:
        Sutton, G. P., & Biblarz, O. (2001). Rocket Propulsion Elements (7th ed.).
        Wiley. Eq. 2-18 (p. 34) defines the characteristic velocity and Eq. 3-32
        (p. 64) gives it in terms of the chamber state.
    """
    if not gas_constant > 0.0:
        raise ValueError(f"Gas constant must be positive, got {gas_constant} J/(kg-K).")
    if not flame_temperature > 0.0:
        raise ValueError(
            f"Flame temperature must be positive, got {flame_temperature} K."
        )
    return (
        gas_constant * flame_temperature
    ) ** 0.5 / isentropic.get_choked_flow_function(isentropic_exponent)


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

"""Performance metrics and calculations."""

import numpy as np
import numpy.typing as npt
import scipy.constants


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

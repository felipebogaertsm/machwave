"""Performance metrics and calculations."""

import dataclasses

import numpy as np
import numpy.typing as npt
import scipy.constants

import machwave.core.compressible_flow.isentropic as isentropic


@dataclasses.dataclass(frozen=True, kw_only=True)
class CombustionProducts:
    """
    Chamber state of the combustion products, as the mass balance sees it.

    Attributes:
        gas_constant: Specific gas constant of the chamber products, positive
            [J/(kg-K)].
        adiabatic_flame_temperature: Adiabatic flame temperature, positive [K].
        isentropic_exponent: Isentropic exponent of the chamber products, greater
            than 1.

    Raises:
        ValueError: If the gas constant or the flame temperature is not positive, or
            the isentropic exponent is not greater than 1.
    """

    gas_constant: float
    adiabatic_flame_temperature: float
    isentropic_exponent: float

    def __post_init__(self) -> None:
        if not self.gas_constant > 0.0:
            raise ValueError(
                f"Gas constant must be positive, got {self.gas_constant} J/(kg-K)."
            )
        if not self.adiabatic_flame_temperature > 0.0:
            raise ValueError(
                "Adiabatic flame temperature must be positive, got "
                f"{self.adiabatic_flame_temperature} K."
            )
        if not self.isentropic_exponent > 1.0:
            raise ValueError(
                "Isentropic exponent must be greater than 1, got "
                f"{self.isentropic_exponent}."
            )


def get_ideal_characteristic_velocity(
    combustion_products: CombustionProducts,
) -> float:
    """
    Get the ideal characteristic velocity of the combustion products.

    It is a property of the propellant at the chamber conditions. The ratio of chamber
    pressure times throat area to nozzle mass flow equals it only while the throat is
    choked. The flow function uses the chamber isentropic exponent, which treats the
    composition as frozen from the chamber to the throat.

    Verified, not validated: it matches the closed form and the outflow of a lossless
    choked nozzle in the mass balance, and no measured data. It is only as good as its
    inputs, which come from CEA at each chamber pressure or from the fixed properties
    of a formulation.

    Args:
        combustion_products: Chamber state of the combustion products.

    Returns:
        Ideal characteristic velocity [m/s].

    References:
        Sutton, G. P., & Biblarz, O. (2001). Rocket Propulsion Elements (7th ed.).
        Wiley. Eq. 3-32.
    """
    return (
        combustion_products.gas_constant
        * combustion_products.adiabatic_flame_temperature
    ) ** 0.5 / isentropic.get_choked_flow_function(
        combustion_products.isentropic_exponent
    )


def get_characteristic_velocity(
    combustion_products: CombustionProducts,
    characteristic_velocity_efficiency: float,
) -> float:
    """
    Get the real characteristic velocity, the ideal one derated by its efficiency.

    The mass balance takes its nozzle outflow from this value, so it is the
    characteristic velocity a choked nozzle delivers.

    Args:
        combustion_products: Chamber state of the combustion products.
        characteristic_velocity_efficiency: Ratio of the real to the ideal
            characteristic velocity (0, 1].

    Returns:
        Real characteristic velocity [m/s].

    Raises:
        ValueError: If the characteristic velocity efficiency is not in (0, 1].

    References:
        Sutton, G. P., & Biblarz, O. (2001). Rocket Propulsion Elements (7th ed.).
        Wiley. Section 3.3, p. 64, typical efficiencies of 0.92 to 0.995.
    """
    if not 0.0 < characteristic_velocity_efficiency <= 1.0:
        raise ValueError(
            "Characteristic velocity efficiency must be in (0, 1], got "
            f"{characteristic_velocity_efficiency}."
        )
    return characteristic_velocity_efficiency * get_ideal_characteristic_velocity(
        combustion_products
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

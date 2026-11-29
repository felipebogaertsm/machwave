"""Performance metrics and calculations."""

import dataclasses

import numpy as np
import numpy.typing as npt
import scipy.constants

import machwave.core.compressible_flow.isentropic as isentropic

MINIMUM_CHARACTERISTIC_VELOCITY_EFFICIENCY = 0.0  # exclusive
MAXIMUM_CHARACTERISTIC_VELOCITY_EFFICIENCY = 1.0  # inclusive


def check_characteristic_velocity_efficiency(efficiency: float) -> None:
    """
    Reject a characteristic velocity efficiency outside (0, 1].

    Args:
        efficiency: Ratio of the real to the ideal characteristic velocity.

    Raises:
        ValueError: If the efficiency is not in (0, 1].
    """
    if not (
        MINIMUM_CHARACTERISTIC_VELOCITY_EFFICIENCY
        < efficiency
        <= MAXIMUM_CHARACTERISTIC_VELOCITY_EFFICIENCY
    ):
        raise ValueError(
            f"Characteristic velocity efficiency must be in (0, 1], got {efficiency}."
        )


@dataclasses.dataclass(frozen=True, kw_only=True)
class CombustionProducts:
    """
    Chamber state of the combustion products, as the mass balance sees it.

    The ideal characteristic velocity is a property of these products. The ratio of
    chamber pressure times throat area to nozzle mass flow equals it only while the
    throat is choked. The flow function uses the chamber isentropic exponent, which
    treats the composition as frozen from the chamber to the throat.

    Verified, not validated: the characteristic velocity matches the closed form and
    the outflow of a choked nozzle in the mass balance, and no measured data. It is
    only as good as its inputs, which come from CEA at each chamber pressure or from
    the fixed properties of a formulation.

    Attributes:
        gas_constant: Specific gas constant of the chamber products, positive
            [J/(kg-K)].
        adiabatic_flame_temperature: Adiabatic flame temperature, positive [K].
        isentropic_exponent: Isentropic exponent of the chamber products, greater
            than 1. The Vandenkerckhove function checks it.

    Raises:
        ValueError: If the gas constant or the flame temperature is not positive.

    References:
        Sutton, G. P., & Biblarz, O. (2001). Rocket Propulsion Elements (7th ed.).
        Wiley. Eq. 2-18 (p. 34) defines the characteristic velocity, Eq. 3-32
        (p. 64) gives it in terms of the chamber state, and p. 64 gives typical
        efficiencies of 0.92 to 0.995.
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

    @property
    def pressure_to_density_ratio(self) -> float:
        """Product of the gas constant and the flame temperature, P/rho [J/kg]."""
        return self.gas_constant * self.adiabatic_flame_temperature

    @property
    def ideal_characteristic_velocity(self) -> float:
        """Ideal characteristic velocity, sqrt(R * T0) over Γ [m/s]."""
        return self.pressure_to_density_ratio**0.5 / (
            isentropic.get_choked_flow_function(self.isentropic_exponent)
        )

    def get_characteristic_velocity(self, efficiency: float) -> float:
        """
        Get the real characteristic velocity, the ideal one derated by an efficiency.

        The mass balance takes its nozzle outflow from this value, so it is the
        characteristic velocity a choked nozzle delivers.

        Args:
            efficiency: Ratio of the real to the ideal characteristic velocity (0, 1].

        Returns:
            Real characteristic velocity [m/s].

        Raises:
            ValueError: If the efficiency is not in (0, 1].
        """
        check_characteristic_velocity_efficiency(efficiency)
        return efficiency * self.ideal_characteristic_velocity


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

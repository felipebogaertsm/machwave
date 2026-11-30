from typing import Callable

import machwave.core.compressible_flow.isentropic as isentropic
import machwave.core.compressible_flow.nozzle as nozzle


def _zero_volume_rate(chamber_pressure: float) -> float:
    """Free chamber volume rate for a rigid chamber: zero at any pressure."""
    return 0.0


def compute_chamber_pressure_mass_balance(
    chamber_pressure: float,
    external_pressure: float,
    mass_flow_in: Callable[[float], float],
    free_chamber_volume: float,
    throat_area: float,
    k: float,
    R: float,
    flame_temperature: float,
    characteristic_velocity: float,
    nozzle_discharge_coefficient: float = 1.0,
    free_chamber_volume_rate: Callable[[float], float] = _zero_volume_rate,
) -> tuple[float]:
    """
    Right-hand side of the chamber pressure ODE from a control-volume mass balance.

    Handles both choked and subsonic nozzle flow. The real characteristic velocity
    sets the outflow in both regimes, and the stored gas stays at the adiabatic flame
    temperature.

    Args:
        chamber_pressure: Chamber pressure [Pa].
        external_pressure: External pressure [Pa].
        mass_flow_in: Callable mapping chamber pressure to the mass flow rate
            into the chamber [kg/s].
        free_chamber_volume: Chamber free volume [m^3].
        throat_area: Geometric nozzle throat area [m^2].
        k: Isentropic exponent of the chamber products.
        R: Specific gas constant of the chamber products [J/(kg-K)].
        flame_temperature: Adiabatic flame temperature [K].
        characteristic_velocity: Real characteristic velocity of the chamber products
            [m/s].
        nozzle_discharge_coefficient: Nozzle discharge coefficient.
        free_chamber_volume_rate: Callable mapping chamber pressure to the rate of
            change of chamber free volume [m^3/s]. Defaults to a callable returning 0,
            i.e. constant free volume.

    Returns:
        Derivative of chamber pressure with respect to time, as a one-tuple.

    Raises:
        ValueError: If the characteristic velocity is not positive.

    References:
        Seidel, H. H. (1965). Transient Chamber Pressure and Thrust in Solid Rocket
        Motors. Brown Engineering Company (DTIC AD-613962). Eqs. 19, 20 and 35.

        Sutton, G. P., & Biblarz, O. (2001). Rocket Propulsion Elements (7th ed.).
        Wiley. Eq. 3-24 (p. 59), the mass flow through a choked throat.
    """
    if not characteristic_velocity > 0.0:
        raise ValueError(
            "Characteristic velocity must be positive, got "
            f"{characteristic_velocity} m/s."
        )
    inflow = mass_flow_in(chamber_pressure)
    volume_rate = free_chamber_volume_rate(chamber_pressure)

    critical_pressure_ratio = isentropic.get_critical_pressure_ratio(k=k)
    # A chamber at or below ambient drives nothing out of the nozzle. Holding
    # the ratio at one takes the subsonic branch to zero outflow there,
    # rather than to the root of a negative number; flow back in through the
    # nozzle is not modeled.
    pressure_ratio = min(external_pressure / chamber_pressure, 1.0)

    if pressure_ratio <= critical_pressure_ratio:  # choked
        flow_function_ratio = 1.0
    else:
        subsonic_flow_function = (
            ((2 * k / (k - 1)) ** 0.5)
            * pressure_ratio ** (1 / k)
            * (1 - pressure_ratio ** ((k - 1) / k)) ** 0.5
        )
        flow_function_ratio = (
            subsonic_flow_function / isentropic.get_choked_flow_function(k)
        )

    effective_throat_area = nozzle.get_effective_nozzle_throat_area(
        throat_area, nozzle_discharge_coefficient
    )
    mass_flow_out = (
        chamber_pressure
        * effective_throat_area
        * flow_function_ratio
        / characteristic_velocity
    )

    chamber_pressure_derivative = (R * flame_temperature / free_chamber_volume) * (
        inflow - mass_flow_out
    ) - chamber_pressure * volume_rate / free_chamber_volume
    return (chamber_pressure_derivative,)

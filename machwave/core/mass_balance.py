from typing import Callable

import machwave.core.compressible_flow.isentropic as isentropic
import machwave.core.compressible_flow.nozzle as nozzle
import machwave.core.performance as performance


def _zero_volume_rate(chamber_pressure: float) -> float:
    """Free chamber volume rate for a rigid chamber: zero at any pressure."""
    return 0.0


def compute_chamber_pressure_mass_balance(
    chamber_pressure: float,
    external_pressure: float,
    mass_flow_in: Callable[[float], float],
    free_chamber_volume: float,
    throat_area: float,
    combustion_products: performance.CombustionProducts,
    characteristic_velocity_efficiency: float = 1.0,
    nozzle_discharge_coefficient: float = 1.0,
    free_chamber_volume_rate: Callable[[float], float] = _zero_volume_rate,
) -> tuple[float]:
    """
    Right-hand side of the chamber pressure ODE from a control-volume mass balance.

    Handles both choked and subsonic nozzle flow.

    The nozzle outflow is the chamber pressure times the effective throat area over
    the real characteristic velocity, so a choked nozzle delivers that fraction of the
    ideal characteristic velocity. Subsonic outflow takes the same real characteristic
    velocity, scaled by the ratio of its flow function to the choked one, which treats
    the loss as a loss of energy in the `sqrt(R * T0)` term. The stored gas keeps the
    adiabatic flame temperature. The flow functions use the chamber isentropic
    exponent, which treats the composition as frozen from the chamber to the throat.

    Verified, not validated: the outflow scales as one over the efficiency in both
    regimes, the storage term does not depend on it and the outflow is continuous
    where the nozzle chokes. The efficiency is a user input and the chamber state comes
    from CEA at each chamber pressure or from the fixed properties of a formulation,
    so no measured data is compared.

    Args:
        chamber_pressure: Chamber pressure [Pa].
        external_pressure: External pressure [Pa].
        mass_flow_in: Callable mapping chamber pressure to the mass flow rate
            into the chamber [kg/s]. It is evaluated at each Runge-Kutta stage
            pressure, keeping the pressure-dependent inflow consistent with
            the outflow term.
        free_chamber_volume: Chamber free volume [m^3].
        throat_area: Geometric nozzle throat area [m^2].
        combustion_products: Chamber state of the combustion products.
        characteristic_velocity_efficiency: Ratio of the real to the ideal
            characteristic velocity (0, 1].
        nozzle_discharge_coefficient: Nozzle discharge coefficient.
        free_chamber_volume_rate: Callable mapping chamber pressure to the rate
            of change of chamber free volume [m^3/s]. Defaults to a callable
            returning 0, i.e. constant free volume.

    Returns:
        Derivative of chamber pressure with respect to time, as a one-tuple.

    Raises:
        ValueError: If the characteristic velocity efficiency is not in (0, 1].

    References:
        Seidel, H. H. (1965). Transient Chamber Pressure and Thrust in Solid Rocket
        Motors. Brown Engineering Company (DTIC AD-613962). Eqs. 19, 20 and 35.

        Sutton, G. P., & Biblarz, O. (2001). Rocket Propulsion Elements (7th ed.).
        Wiley. Eq. 3-24 (p. 59), the mass flow through a choked throat.
    """
    characteristic_velocity = combustion_products.get_characteristic_velocity(
        characteristic_velocity_efficiency
    )
    inflow = mass_flow_in(chamber_pressure)
    volume_rate = free_chamber_volume_rate(chamber_pressure)

    isentropic_exponent = combustion_products.isentropic_exponent
    critical_pressure_ratio = isentropic.get_critical_pressure_ratio(
        k=isentropic_exponent
    )
    # A chamber at or below ambient drives nothing out of the nozzle. Holding
    # the ratio at one takes the subsonic branch to zero outflow there,
    # rather than to the root of a negative number; flow back in through the
    # nozzle is not modeled.
    pressure_ratio = min(external_pressure / chamber_pressure, 1.0)

    if pressure_ratio <= critical_pressure_ratio:  # choked
        flow_function_ratio = 1.0
    else:
        subsonic_flow_function = (
            ((2 * isentropic_exponent / (isentropic_exponent - 1)) ** 0.5)
            * pressure_ratio ** (1 / isentropic_exponent)
            * (1 - pressure_ratio ** ((isentropic_exponent - 1) / isentropic_exponent))
            ** 0.5
        )
        flow_function_ratio = subsonic_flow_function / (
            isentropic.get_choked_flow_function(isentropic_exponent)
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

    chamber_pressure_derivative = (
        combustion_products.pressure_to_density_ratio
        / free_chamber_volume
        * (inflow - mass_flow_out)
        - chamber_pressure * volume_rate / free_chamber_volume
    )
    return (chamber_pressure_derivative,)

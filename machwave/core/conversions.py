import typing

import numpy as np
import numpy.typing as npt
import scipy.constants

FloatOrArray = typing.TypeVar("FloatOrArray", float, npt.NDArray[np.float64])


def convert_pa_to_psi(pressure_pa: float) -> float:
    """
    Converts pressure in Pascal to psi.

    Args:
        pressure_pa: Pressure [Pa].

    Returns:
        Pressure [psi].
    """
    return pressure_pa / scipy.constants.psi


def convert_psi_to_pa(pressure_psi: float) -> float:
    """
    Converts pressure in psi to Pascal.

    Args:
        pressure_psi: Pressure [psi].

    Returns:
        Pressure [Pa].
    """
    return pressure_psi * scipy.constants.psi


def convert_pa_to_mpa(pressure_pa: FloatOrArray) -> FloatOrArray:
    """
    Converts pressure in Pascal to MPa.

    Args:
        pressure_pa: Pressure [Pa], scalar or array.

    Returns:
        Pressure [MPa], with the same shape as the input.
    """
    return pressure_pa * 1e-6


def convert_mpa_to_pa(pressure_mpa: float) -> float:
    """
    Converts pressure in MPa to Pascal.

    Args:
        pressure_mpa: Pressure [MPa].

    Returns:
        Pressure [Pa].
    """
    return pressure_mpa / 1e-6


def convert_mass_flux_metric_to_imperial(mass_flux_metric: float) -> float:
    """
    Converts mass flux in kg/s-m-m to lb/s-in-in.

    Args:
        mass_flux_metric: Mass flux [kg/s-m-m].

    Returns:
        Mass flux [lb/s-in-in].
    """
    return mass_flux_metric * 1.42233e-3


def convert_mass_flux_imperial_to_metric(mass_flux_imperial: float) -> float:
    """
    Converts mass flux in lb/s-in-in to kg/s-m-m.

    Args:
        mass_flux_imperial: Mass flux [lb/s-in-in].

    Returns:
        Mass flux [kg/s-m-m].
    """
    return mass_flux_imperial / 1.42233e-3


def convert_mass_flux_cgs_to_metric(mass_flux_cgs: float) -> float:
    """
    Converts mass flux in g/s-cm-cm to kg/s-m-m.

    Args:
        mass_flux_cgs: Mass flux [g/s-cm-cm].

    Returns:
        Mass flux [kg/s-m-m].
    """
    return mass_flux_cgs * 10.0


def convert_burn_rate_coefficient_to_metric(a_imperial: float, n: float) -> float:
    """
    Converts burn rate coefficient from imperial to metric units.

    Args:
        a_imperial: Burn rate coefficient in imperial units [in/s/(lb/in^2)^n].
        n: Burn rate exponent.

    Returns:
        Burn rate coefficient in metric units [m/s/(kg/m^2)^n].
    """
    return a_imperial * 25.4 / (0.0069**n)


def convert_rankine_to_kelvin(temperature_rankine: float) -> float:
    """
    Converts temperature in Rankine to Kelvin.

    Args:
        temperature_rankine: Temperature [R].

    Returns:
        Temperature [K].
    """
    return temperature_rankine * 5 / 9


def convert_lbft3_to_kgm3(density_lbft3: float) -> float:
    """
    Convert density in lb/ft^3 to kg/m^3.

    Args:
        density_lbft3: Density [lb/ft^3].

    Returns:
        Density [kg/m^3].
    """
    return density_lbft3 * 16.01846337


def convert_meter_to_inch(measure: float) -> float:
    """
    Converts distance in meters to inches.

    Args:
        measure: Distance [m].

    Returns:
        Distance in inches.
    """
    return measure / 0.0254


def convert_inch_to_meter(measure: float) -> float:
    """
    Converts distance in inches to meters.

    Args:
        measure: Distance [in].

    Returns:
        Distance in meters.
    """
    return measure * 0.0254


def convert_meter_to_micrometer(measure: float) -> float:
    """
    Converts distance in meters to micrometers.

    Args:
        measure: Distance [m].

    Returns:
        Distance in micrometers.
    """
    return measure * 1e6


def convert_meter_to_millimeter(measure: float) -> float:
    """
    Converts distance in meters to millimeters.

    Args:
        measure: Distance [m].

    Returns:
        Distance [mm].
    """
    return measure * 1e3


def convert_millimeter_per_second_to_meter_per_second(speed: float) -> float:
    """
    Converts speed in millimeters per second to meters per second.

    Args:
        speed: Speed [mm/s].

    Returns:
        Speed [m/s].
    """
    return speed * 1e-3


def convert_joules_per_mol_to_cal_per_mol(enthalpy_j_per_mol: float) -> float:
    """
    Converts enthalpy in J/mol to cal/mol.

    Args:
        enthalpy_j_per_mol: Enthalpy [J/mol].

    Returns:
        Enthalpy in cal/mol.
    """
    return enthalpy_j_per_mol / 4.184


def convert_cal_per_mol_to_joules_per_mol(enthalpy_cal_per_mol: float) -> float:
    """
    Converts enthalpy in cal/mol to J/mol.

    Args:
        enthalpy_cal_per_mol: Enthalpy [cal/mol].

    Returns:
        Enthalpy [J/mol].
    """
    return enthalpy_cal_per_mol * 4.184


def convert_kgm3_to_gcc(density_kgm3: float) -> float:
    """
    Converts density in kg/m^3 to g/cc.

    Args:
        density_kgm3: Density [kg/m^3].

    Returns:
        Density in g/cc.
    """
    return density_kgm3 / 1000.0


def convert_mass_fraction_to_mol_per_100_g(
    mass_fraction: float, molar_mass_g_per_mol: float
) -> float:
    """
    Converts the mass fraction of a species to moles per 100 g of mixture.

    Args:
        mass_fraction: Mass fraction of the species.
        molar_mass_g_per_mol: Molar mass of the species [g/mol].

    Returns:
        Species content [mol/100 g].
    """
    return 100.0 * mass_fraction / molar_mass_g_per_mol


def convert_g_per_mol_to_kg_per_mol(molar_mass_g_per_mol: float) -> float:
    """
    Converts molar mass in g/mol to kg/mol.

    Args:
        molar_mass_g_per_mol: Molar mass [g/mol].

    Returns:
        Molar mass [kg/mol].
    """
    return molar_mass_g_per_mol / scipy.constants.kilo


def convert_degrees_to_radians(angle_degrees: FloatOrArray) -> FloatOrArray:
    """
    Converts an angle in degrees to radians.

    Args:
        angle_degrees: Angle [deg].

    Returns:
        Angle [rad].
    """
    return angle_degrees * scipy.constants.degree

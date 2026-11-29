import numpy as np
import pytest

import machwave.core.mass_balance as mass_balance
import machwave.core.performance as core_performance


def test_get_total_impulse_constant_thrust():
    thrust = np.array([500.0, 500.0, 500.0])
    time = np.array([0.0, 1.0, 2.0])
    impulse = core_performance.get_total_impulse(thrust, time)
    assert impulse == pytest.approx(1000.0)


def test_get_total_impulse_linear_ramp():
    thrust = np.array([0.0, 1000.0])
    time = np.array([0.0, 2.0])
    impulse = core_performance.get_total_impulse(thrust, time)
    assert impulse == pytest.approx(1000.0)


def test_get_specific_impulse():
    total_impulse = 2500
    initial_propellant_mass = 100
    specific_impulse = core_performance.get_specific_impulse(
        total_impulse, initial_propellant_mass
    )
    assert specific_impulse == pytest.approx(2.542, rel=1e-2)


def test_get_specific_impulse_is_nan_when_no_propellant_was_expelled():
    assert np.isnan(core_performance.get_specific_impulse(2500.0, 0.0))


def test_ideal_characteristic_velocity_is_the_root_of_r_t_over_the_flow_function():
    """c* = sqrt(R T0) / Γ, which for k = 1.4 has Γ = 0.684731."""
    combustion_products = core_performance.CombustionProducts(
        gas_constant=320.0, adiabatic_flame_temperature=2_800.0, isentropic_exponent=1.4
    )

    ideal_characteristic_velocity = core_performance.get_ideal_characteristic_velocity(
        combustion_products
    )

    # Γ is given to six significant figures
    assert ideal_characteristic_velocity == pytest.approx(
        np.sqrt(320.0 * 2_800.0) / 0.684731, rel=1e-6
    )


@pytest.mark.parametrize("characteristic_velocity_efficiency", [1.0, 0.9])
def test_characteristic_velocity_is_the_efficiency_times_the_ideal_one(
    characteristic_velocity_efficiency,
):
    combustion_products = core_performance.CombustionProducts(
        gas_constant=320.0, adiabatic_flame_temperature=2_800.0, isentropic_exponent=1.2
    )

    # one multiplication, so only round-off separates them
    assert core_performance.get_characteristic_velocity(
        combustion_products, characteristic_velocity_efficiency
    ) == pytest.approx(
        characteristic_velocity_efficiency
        * core_performance.get_ideal_characteristic_velocity(combustion_products),
        rel=1e-12,
    )


@pytest.mark.parametrize("characteristic_velocity_efficiency", [0.0, -0.5, 1.01])
def test_characteristic_velocity_rejects_an_efficiency_outside_its_range(
    characteristic_velocity_efficiency,
):
    combustion_products = core_performance.CombustionProducts(
        gas_constant=320.0, adiabatic_flame_temperature=2_800.0, isentropic_exponent=1.2
    )

    with pytest.raises(
        ValueError, match=r"Characteristic velocity efficiency must be in \(0, 1\]"
    ):
        core_performance.get_characteristic_velocity(
            combustion_products, characteristic_velocity_efficiency
        )


@pytest.mark.parametrize("chamber_pressure", [2.0e6, 7.0e6])
def test_ideal_characteristic_velocity_is_what_a_choked_nozzle_delivers(
    chamber_pressure,
):
    """With no loss, P0 At over the mass balance outflow is the ideal c*."""
    combustion_products = core_performance.CombustionProducts(
        gas_constant=320.0, adiabatic_flame_temperature=2_800.0, isentropic_exponent=1.2
    )
    free_chamber_volume = 1.0e-3
    throat_area = 1.0e-4
    (pressure_rate,) = mass_balance.compute_chamber_pressure_mass_balance(
        chamber_pressure=chamber_pressure,
        external_pressure=101_325.0,
        mass_flow_in=lambda _chamber_pressure: 0.0,
        free_chamber_volume=free_chamber_volume,
        throat_area=throat_area,
        combustion_products=combustion_products,
    )
    # with no inflow, dP/dt = -(R T0 / V) * outflow
    nozzle_mass_flow = (
        -pressure_rate
        * free_chamber_volume
        / (
            combustion_products.gas_constant
            * combustion_products.adiabatic_flame_temperature
        )
    )

    # the outflow is computed from this value, so only round-off separates them
    assert chamber_pressure * throat_area / nozzle_mass_flow == pytest.approx(
        core_performance.get_ideal_characteristic_velocity(combustion_products),
        rel=1e-12,
    )


@pytest.mark.parametrize(
    "gas_constant, adiabatic_flame_temperature, isentropic_exponent, message",
    [
        (0.0, 2_800.0, 1.2, "Gas constant must be positive"),
        (320.0, -1.0, 1.2, "Adiabatic flame temperature must be positive"),
        (320.0, 2_800.0, 1.0, "Isentropic exponent must be greater than 1"),
    ],
)
def test_combustion_products_reject_unphysical_properties(
    gas_constant, adiabatic_flame_temperature, isentropic_exponent, message
):
    with pytest.raises(ValueError, match=message):
        core_performance.CombustionProducts(
            gas_constant=gas_constant,
            adiabatic_flame_temperature=adiabatic_flame_temperature,
            isentropic_exponent=isentropic_exponent,
        )

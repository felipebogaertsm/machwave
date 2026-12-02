import numpy as np
import pytest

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


def test_get_ideal_characteristic_velocity_matches_its_closed_form():
    """c* = sqrt(R T0) / Γ, which for k = 1.4 has Γ = 0.684731."""
    ideal_characteristic_velocity = core_performance.get_ideal_characteristic_velocity(
        gas_constant=320.0, flame_temperature=2_800.0, isentropic_exponent=1.4
    )

    # Γ is given to six significant figures
    assert ideal_characteristic_velocity == pytest.approx(
        (320.0 * 2_800.0) ** 0.5 / 0.684731, rel=1e-6
    )


@pytest.mark.parametrize(
    "gas_constant, flame_temperature, message",
    [
        (0.0, 2_800.0, "Gas constant must be positive"),
        (320.0, 0.0, "Flame temperature must be positive"),
        (320.0, -1.0, "Flame temperature must be positive"),
    ],
)
def test_get_ideal_characteristic_velocity_rejects_an_unphysical_chamber_state(
    gas_constant, flame_temperature, message
):
    with pytest.raises(ValueError, match=message):
        core_performance.get_ideal_characteristic_velocity(
            gas_constant=gas_constant,
            flame_temperature=flame_temperature,
            isentropic_exponent=1.2,
        )

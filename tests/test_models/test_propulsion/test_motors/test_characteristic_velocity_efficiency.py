"""The characteristic velocity efficiency lives on the motor, not the propellant."""

import pytest

import machwave.models.propellants.formulations.solid as solid_propellants
from tests.factories import (
    BiliquidEngineFactory,
    BiliquidPropellantFactory,
    SolidMotorFactory,
)


def test_solid_motor_defaults_to_0_95():
    """A solid motor built without an explicit value uses the 0.95 default."""
    motor = SolidMotorFactory.build()
    assert motor.characteristic_velocity_efficiency == 0.95


def test_biliquid_engine_defaults_to_0_95():
    """A biliquid engine built without an explicit value uses the 0.95 default."""
    engine = BiliquidEngineFactory.build()
    assert engine.characteristic_velocity_efficiency == 0.95


def test_solid_motor_accepts_explicit_value():
    """An explicit characteristic velocity efficiency overrides the default."""
    motor = SolidMotorFactory.build(characteristic_velocity_efficiency=0.88)
    assert motor.characteristic_velocity_efficiency == 0.88


def test_biliquid_engine_carries_characteristic_velocity_efficiency():
    """The biliquid engine carries the efficiency at the motor level."""
    engine = BiliquidEngineFactory.build(characteristic_velocity_efficiency=0.97)
    assert engine.characteristic_velocity_efficiency == 0.97


@pytest.mark.parametrize("characteristic_velocity_efficiency", [1e-9, 1.0])
def test_boundary_values_are_allowed(characteristic_velocity_efficiency):
    """The open-lower/closed-upper range (0, 1] accepts near-zero and unity."""
    motor = SolidMotorFactory.build(
        characteristic_velocity_efficiency=characteristic_velocity_efficiency
    )
    assert (
        motor.characteristic_velocity_efficiency == characteristic_velocity_efficiency
    )


@pytest.mark.parametrize("factory", [SolidMotorFactory, BiliquidEngineFactory])
@pytest.mark.parametrize("characteristic_velocity_efficiency", [-0.1, 0.0, 1.01, 2.0])
def test_out_of_range_efficiency_raises(factory, characteristic_velocity_efficiency):
    """Values outside (0, 1] are rejected at construction, for every motor type."""
    with pytest.raises(
        ValueError, match=r"Characteristic velocity efficiency must be in \(0, 1\]"
    ):
        factory.build(
            characteristic_velocity_efficiency=characteristic_velocity_efficiency
        )


@pytest.mark.parametrize("characteristic_velocity_efficiency", [1.0, 0.9])
def test_characteristic_velocity_is_the_efficiency_times_the_ideal_one(
    characteristic_velocity_efficiency,
):
    motor = SolidMotorFactory.build(
        characteristic_velocity_efficiency=characteristic_velocity_efficiency
    )

    # one multiplication, so only round-off separates them
    assert motor.get_characteristic_velocity(1_500.0) == pytest.approx(
        characteristic_velocity_efficiency * 1_500.0, rel=1e-12
    )


@pytest.mark.parametrize("characteristic_velocity_efficiency", [0.0, 1.01])
def test_an_efficiency_assigned_after_construction_is_rejected_when_used(
    characteristic_velocity_efficiency,
):
    """A Monte Carlo sample is assigned, not passed in, so it is checked on use."""
    motor = SolidMotorFactory.build()
    motor.characteristic_velocity_efficiency = characteristic_velocity_efficiency

    with pytest.raises(
        ValueError, match=r"Characteristic velocity efficiency must be in \(0, 1\]"
    ):
        motor.get_characteristic_velocity(1_500.0)


def test_propellants_do_not_carry_the_characteristic_velocity_efficiency():
    """Neither propellant category carries the efficiency."""
    assert not hasattr(solid_propellants.KNDX, "characteristic_velocity_efficiency")
    assert not hasattr(
        BiliquidPropellantFactory.build(), "characteristic_velocity_efficiency"
    )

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


@pytest.mark.parametrize("value", [1e-9, 1.0])
def test_boundary_values_are_allowed(value):
    """The open-lower/closed-upper range (0, 1] accepts near-zero and unity."""
    motor = SolidMotorFactory.build(characteristic_velocity_efficiency=value)
    assert motor.characteristic_velocity_efficiency == value


@pytest.mark.parametrize("factory", [SolidMotorFactory, BiliquidEngineFactory])
@pytest.mark.parametrize("value", [-0.1, 0.0, 1.01, 2.0])
def test_out_of_range_efficiency_raises(factory, value):
    """Values outside (0, 1] are rejected at construction, for every motor type."""
    with pytest.raises(ValueError, match="characteristic_velocity_efficiency"):
        factory.build(characteristic_velocity_efficiency=value)


def test_propellant_no_longer_carries_characteristic_velocity_efficiency():
    """Neither propellant category carries the efficiency."""
    assert not hasattr(solid_propellants.KNDX, "characteristic_velocity_efficiency")
    assert not hasattr(
        BiliquidPropellantFactory.build(), "characteristic_velocity_efficiency"
    )

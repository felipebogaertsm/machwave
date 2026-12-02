"""A biliquid engine feeds CEA each component at the state its tank is loaded at."""

import pytest

from tests.factories import (
    BiliquidEngineFactory,
    BiliquidPropellantFactory,
    FuelComponentFactory,
    OxidizerComponentFactory,
    StackedTankPressureFedFeedSystemFactory,
    TankFactory,
)

TANK_TEMPERATURE = 300.0  # [K]
OTHER_TEMPERATURE = 290.0  # [K]


def _build_engine(oxidizer_temperature: float, fuel_temperature: float):
    oxidizer = OxidizerComponentFactory.build(initial_temperature=oxidizer_temperature)
    fuel = FuelComponentFactory.build(initial_temperature=fuel_temperature)
    return BiliquidEngineFactory.build(
        propellant=BiliquidPropellantFactory.build(components=[oxidizer, fuel]),
        feed_system=StackedTankPressureFedFeedSystemFactory.build(
            oxidizer_tank=TankFactory.build(
                fluid_name="N2O", temperature=TANK_TEMPERATURE
            ),
            fuel_tank=TankFactory.build(
                fluid_name="Ethanol",
                volume=0.008,
                initial_fluid_mass=3.0,
                temperature=TANK_TEMPERATURE,
                isothermal=True,
            ),
        ),
    )


def test_accepts_components_at_their_tank_temperature():
    engine = _build_engine(TANK_TEMPERATURE, TANK_TEMPERATURE)
    assert engine.feed_system is not None


def test_rejects_oxidizer_off_its_tank_temperature():
    with pytest.raises(ValueError, match="initial_temperature of oxidizer"):
        _build_engine(OTHER_TEMPERATURE, TANK_TEMPERATURE)


def test_rejects_fuel_off_its_tank_temperature():
    with pytest.raises(ValueError, match="initial_temperature of fuel"):
        _build_engine(TANK_TEMPERATURE, OTHER_TEMPERATURE)

import copy

import CoolProp.CoolProp as CP
import pytest

from tests.factories import PressurantBottleFactory, UnlimitedPressurantSupplyFactory


@pytest.mark.parametrize("pressurant_name", ["Nitrogen", "Helium"])
@pytest.mark.parametrize("remaining_fraction", [1.0, 0.7, 0.4])
def test_the_bottle_expands_at_constant_entropy(pressurant_name, remaining_fraction):
    bottle = PressurantBottleFactory.build(pressurant_name=pressurant_name)
    loaded = ("T", bottle.initial_temperature, "P", bottle.initial_pressure)
    loaded_density = CP.PropsSI("D", *loaded, pressurant_name)

    state = bottle.get_state(
        (1.0 - remaining_fraction) * loaded_density * bottle.volume
    )

    assert state.density == pytest.approx(remaining_fraction * loaded_density)
    # a flash from the pressure and temperature gives back the loaded entropy, to the
    # convergence of the two CoolProp flashes
    assert CP.PropsSI(
        "S", "T", state.temperature, "P", state.pressure, pressurant_name
    ) == pytest.approx(CP.PropsSI("S", *loaded, pressurant_name), rel=1e-8)
    assert CP.PropsSI(
        "D", "T", state.temperature, "P", state.pressure, pressurant_name
    ) == pytest.approx(state.density, rel=1e-8)


def test_the_unlimited_supply_never_changes():
    supply = UnlimitedPressurantSupplyFactory.build()

    assert supply.get_state(0.0) == supply.get_state(1.0e6)


def test_the_bottle_stops_where_its_gas_condenses():
    bottle = PressurantBottleFactory.build()

    # nitrogen from 300 bar and 293.15 K crosses its dew line near 7.5 bar
    with pytest.raises(ValueError, match="condenses"):
        bottle.get_state(0.9 * bottle.loaded_mass)


def test_the_bottle_rejects_more_gas_than_it_holds():
    bottle = PressurantBottleFactory.build()

    with pytest.raises(ValueError, match="holds only"):
        bottle.get_state(bottle.loaded_mass)


def test_a_copied_bottle_gives_the_same_state():
    bottle = PressurantBottleFactory.build()

    assert copy.deepcopy(bottle).get_state(0.1) == bottle.get_state(0.1)


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"volume": 0.0}, "volume must be strictly positive"),
        ({"initial_pressure": 0.0}, "initial_pressure must be strictly positive"),
        ({"initial_temperature": 0.0}, "initial_temperature must be strictly"),
        ({"pressurant_name": "unobtainium"}, "recognized by CoolProp"),
        # liquid at 300 bar and 293.15 K
        ({"pressurant_name": "CarbonDioxide"}, "condenses"),
    ],
)
def test_the_bottle_rejects_invalid_inputs(overrides, match):
    with pytest.raises(ValueError, match=match):
        PressurantBottleFactory.build(**overrides)

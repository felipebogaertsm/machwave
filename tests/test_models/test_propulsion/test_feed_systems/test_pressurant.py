import copy

import CoolProp.CoolProp as CP
import pytest

from tests.factories import PressurantTankFactory, UnlimitedPressurantSupplyFactory


@pytest.mark.parametrize("pressurant_name", ["Nitrogen", "Helium"])
@pytest.mark.parametrize("remaining_fraction", [1.0, 0.7, 0.4])
def test_the_pressurant_tank_expands_at_constant_entropy(
    pressurant_name, remaining_fraction
):
    pressurant_tank = PressurantTankFactory.build(pressurant_name=pressurant_name)
    loaded = (
        "T",
        pressurant_tank.initial_temperature,
        "P",
        pressurant_tank.initial_pressure,
    )
    loaded_density = CP.PropsSI("D", *loaded, pressurant_name)

    state = pressurant_tank.get_state(
        (1.0 - remaining_fraction) * loaded_density * pressurant_tank.volume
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


def test_the_pressurant_tank_stops_where_its_gas_condenses():
    pressurant_tank = PressurantTankFactory.build()

    # nitrogen from 300 bar and 293.15 K crosses its dew line near 7.5 bar
    with pytest.raises(ValueError, match="condenses"):
        pressurant_tank.get_state(0.9 * pressurant_tank.loaded_mass)


def test_the_pressurant_tank_rejects_more_gas_than_it_holds():
    pressurant_tank = PressurantTankFactory.build()

    with pytest.raises(ValueError, match="holds only"):
        pressurant_tank.get_state(pressurant_tank.loaded_mass)


def test_a_copied_pressurant_tank_gives_the_same_state():
    pressurant_tank = PressurantTankFactory.build()

    assert copy.deepcopy(pressurant_tank).get_state(0.1) == pressurant_tank.get_state(
        0.1
    )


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
def test_the_pressurant_tank_rejects_invalid_inputs(overrides, match):
    with pytest.raises(ValueError, match=match):
        PressurantTankFactory.build(**overrides)


@pytest.mark.parametrize(
    ("pressurant_name", "cools"),
    # helium at these temperatures is above its inversion temperature, so it warms
    [("Nitrogen", True), ("Helium", False)],
)
# the CoolProp enthalpy flash fails for nitrogen at 33.8 bar and helium at 2.2 bar
@pytest.mark.parametrize("outlet_pressure", [3.0e6, 3.38e6, 2.2e5])
def test_the_gas_expands_across_a_regulator_at_constant_enthalpy(
    pressurant_name, cools, outlet_pressure
):
    pressurant_tank = PressurantTankFactory.build(
        pressurant_name=pressurant_name, initial_temperature=293.0
    )

    outlet_state = pressurant_tank.get_outlet_state(
        pressurant_tank.initial_state, outlet_pressure=outlet_pressure
    )

    outlet = ("T", outlet_state.temperature, "P", outlet_pressure, pressurant_name)
    # convergence of the flash
    assert CP.PropsSI("H", *outlet) == pytest.approx(
        CP.PropsSI("H", "T", 293.0, "P", 3.0e7, pressurant_name), rel=1e-8
    )
    assert outlet_state.density == pytest.approx(CP.PropsSI("D", *outlet), rel=1e-8)
    assert outlet_state.pressure == outlet_pressure
    assert (outlet_state.temperature < 293.0) == cools


def test_the_gas_does_not_change_across_a_fully_open_regulator():
    pressurant_tank = PressurantTankFactory.build()
    supply_state = pressurant_tank.get_state(0.1)

    outlet_state = pressurant_tank.get_outlet_state(
        supply_state, outlet_pressure=supply_state.pressure
    )

    assert outlet_state == supply_state


def test_a_gas_that_condenses_in_the_regulator_is_rejected():
    # nitrogen from 300 bar and 150 K expands into its two-phase region
    pressurant_tank = PressurantTankFactory.build(initial_temperature=150.0)

    with pytest.raises(ValueError, match="condenses in the regulator"):
        pressurant_tank.get_outlet_state(
            pressurant_tank.initial_state, outlet_pressure=1.0e6
        )


def test_the_unlimited_supply_delivers_at_its_delivery_temperature():
    supply = UnlimitedPressurantSupplyFactory.build(delivery_temperature=280.0)

    outlet_state = supply.get_outlet_state(supply.initial_state, outlet_pressure=3.0e6)

    assert outlet_state.temperature == 280.0

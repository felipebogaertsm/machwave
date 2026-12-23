import math

import CoolProp.CoolProp as CP
import pytest

import machwave.models.feed_systems as feed_systems_models
import machwave.models.feed_systems.lines as line_models
import machwave.models.propellants as propellants_models
from tests.factories import (
    PressureRegulatorFactory,
    PropellantLineFactory,
    RegulatedTankFactory,
    StackedTankPressureFedFeedSystemFactory,
    TankFactory,
    TankPlacementFactory,
    UnlimitedPressurantSupplyFactory,
)

TEMPERATURE = 298.15
SETPOINT_PRESSURE = 7.0e6


@pytest.mark.parametrize("fluid_mass", [5.0, 1.0, 1e-6, 0.0])
def test_the_pressure_holds_at_the_setpoint_down_to_an_empty_tank(fluid_mass):
    state = RegulatedTankFactory.build().get_state(
        line_models.LineState(fluid_mass=fluid_mass)
    )

    assert state.pressure == SETPOINT_PRESSURE
    assert state.temperature == TEMPERATURE
    assert state.liquid_mass == fluid_mass


def test_the_tank_delivers_the_liquid_compressed_to_the_setpoint():
    tank = RegulatedTankFactory.build()

    state = tank.get_state(line_models.LineState(fluid_mass=5.0))

    assert state.density == CP.PropsSI(
        "D", "T", TEMPERATURE, "P", SETPOINT_PRESSURE, "N2O"
    )
    assert state.density > state.saturated_liquid_density


def test_an_empty_tank_delivers_no_fluid():
    state = RegulatedTankFactory.build().get_state(
        line_models.LineState(fluid_mass=0.0)
    )

    assert state.density == 0.0
    assert not state.is_delivering_liquid


@pytest.mark.parametrize(
    ("pressurant_name", "gas_constant", "compressibility_factor"),
    # factors at 293.15 K and 70 bar are within 4% of an ideal gas
    [("Nitrogen", 296.8, 1.0), ("Helium", 2077.1, 1.03)],
)
def test_the_pressurant_density_is_near_the_ideal_gas(
    pressurant_name, gas_constant, compressibility_factor
):
    supply = UnlimitedPressurantSupplyFactory.build(pressurant_name=pressurant_name)

    outlet_state = supply.get_outlet_state(
        supply.initial_state, outlet_pressure=SETPOINT_PRESSURE
    )
    assert outlet_state.density == pytest.approx(
        SETPOINT_PRESSURE / (compressibility_factor * gas_constant * 293.15), rel=0.01
    )


def test_the_pressurant_fills_the_volume_the_liquid_leaves():
    line = PropellantLineFactory.build(tank=RegulatedTankFactory.build())
    feed_system = feed_systems_models.PressureFedFeedSystem([line])
    volume_drained = 1.0e-3
    liquid_density = CP.PropsSI("D", "T", TEMPERATURE, "P", SETPOINT_PRESSURE, "N2O")
    pressurant_density = CP.PropsSI(
        "D", "T", 293.15, "P", SETPOINT_PRESSURE, "Nitrogen"
    )

    line_states = feed_system.get_drained_line_states(
        {line.name: line.initial_state},
        {line.name: liquid_density * volume_drained},
        time_step=0.01,
    )

    assert line_states[line.name].pressurant_mass == pytest.approx(
        pressurant_density * volume_drained, rel=1e-12
    )


def test_a_self_pressurized_tank_takes_no_pressurant():
    line = PropellantLineFactory.build(tank=TankFactory.build())
    feed_system = feed_systems_models.PressureFedFeedSystem([line])

    line_states = feed_system.get_drained_line_states(
        {line.name: line.initial_state}, {line.name: 1.0}, time_step=0.01
    )

    assert line_states[line.name].fluid_mass == 4.0
    assert line_states[line.name].pressurant_mass == 0.0


def test_the_energy_of_the_liquid_matches_its_outflow_enthalpy():
    tank = RegulatedTankFactory.build()
    state = tank.get_state(line_models.LineState(fluid_mass=5.0))

    # h = u + p / rho
    assert tank.get_outflow_specific_enthalpy(state, mass_drained=1.0) == pytest.approx(
        tank.initial_internal_energy / 5.0 + SETPOINT_PRESSURE / state.density,
        rel=1e-9,
    )


def test_the_line_carries_no_internal_energy():
    line = PropellantLineFactory.build(tank=RegulatedTankFactory.build())

    assert line.initial_state == line_models.LineState(fluid_mass=5.0)


def test_the_liquid_is_a_column_at_the_aft_end_of_the_tank():
    placement = TankPlacementFactory.build()
    line = PropellantLineFactory.build(tank=RegulatedTankFactory.build())
    state = line.tank.get_state(line.initial_state)

    center_of_gravity, _ = line.get_mass_properties(state, placement=placement)

    bore_area = math.pi * placement.inner_diameter**2 / 4
    liquid_length = 5.0 / state.density / bore_area
    assert center_of_gravity[0] == pytest.approx(
        placement.nozzle_exit_to_aft_end_distance + liquid_length / 2
    )


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"volume": 0.0}, "volume must be strictly positive"),
        ({"temperature": -1.0}, "temperature must be strictly positive"),
        ({"initial_fluid_mass": -1.0}, "initial_fluid_mass must be non-negative"),
        ({"temperature": 320.0}, "outside the two-phase range"),
        ({"fluid_name": "unobtainium"}, "recognized by CoolProp"),
        ({"initial_fluid_mass": 8.5}, "Tank overfilled"),
    ],
)
def test_the_tank_rejects_invalid_inputs(overrides, match):
    with pytest.raises(ValueError, match=match):
        RegulatedTankFactory.build(**overrides)


def test_the_tank_rejects_a_setpoint_at_the_saturation_pressure():
    saturation_pressure = CP.PropsSI("P", "T", TEMPERATURE, "Q", 0, "N2O")

    with pytest.raises(ValueError, match="must be above the saturation pressure"):
        RegulatedTankFactory.build(
            regulator=PressureRegulatorFactory.build(
                setpoint_pressure=saturation_pressure
            )
        )


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"setpoint_pressure": 0.0}, "setpoint_pressure must be strictly positive"),
        ({"droop_coefficient": -1.0}, "droop_coefficient must be non-negative"),
        (
            {"supply_pressure_coefficient": -0.1},
            "supply_pressure_coefficient must be non-negative",
        ),
        # carbon dioxide is a liquid at 70 bar and 293.15 K
        (
            {
                "supply": UnlimitedPressurantSupplyFactory.build(
                    pressurant_name="CarbonDioxide"
                )
            },
            "is not a gas",
        ),
    ],
)
def test_the_regulator_rejects_invalid_inputs(overrides, match):
    with pytest.raises(ValueError, match=match):
        PressureRegulatorFactory.build(**overrides)


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"delivery_temperature": 0.0}, "delivery_temperature must be strictly"),
        ({"pressurant_name": "unobtainium"}, "recognized by CoolProp"),
    ],
)
def test_the_unlimited_supply_rejects_invalid_inputs(overrides, match):
    with pytest.raises(ValueError, match=match):
        UnlimitedPressurantSupplyFactory.build(**overrides)


@pytest.mark.parametrize("tank_name", ["oxidizer_tank", "fuel_tank"])
def test_a_stack_rejects_a_regulated_tank(tank_name):
    with pytest.raises(ValueError, match="have a regulated tank"):
        StackedTankPressureFedFeedSystemFactory.build(
            **{tank_name: RegulatedTankFactory.build()}
        )


def test_every_line_of_a_pressure_fed_system_runs_on_its_own_tank():
    self_pressurized_tank = TankFactory.build(isothermal=True)
    feed_system = feed_systems_models.PressureFedFeedSystem(
        [
            PropellantLineFactory.build(tank=self_pressurized_tank),
            PropellantLineFactory.build(
                name="fuel",
                role=propellants_models.ComponentRole.FUEL,
                tank=RegulatedTankFactory.build(
                    fluid_name="Ethanol", initial_fluid_mass=3.0
                ),
            ),
        ]
    )

    tank_states = feed_system.get_tank_states(
        {name: line.initial_state for name, line in feed_system.lines.items()}
    )

    assert feed_system.get_head_pressures(tank_states) == {
        "oxidizer": self_pressurized_tank.saturation_pressure,
        "fuel": SETPOINT_PRESSURE,
    }

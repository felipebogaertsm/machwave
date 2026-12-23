import dataclasses

import pytest

import machwave.montecarlo as montecarlo
import machwave.simulation as simulation
import tests.factories as factories


class _Leaf:
    def __init__(self) -> None:
        self.value = montecarlo.MonteCarloParameter(1.0, spread=0.5)


@dataclasses.dataclass(frozen=True, slots=True)
class _FrozenSlottedLeaf:
    parameter: float


@dataclasses.dataclass(frozen=True)
class _FrozenLeaf:
    parameter: float


@dataclasses.dataclass(frozen=True, slots=True)
class _BoundedFrozenLeaf:
    parameter: float

    def __post_init__(self) -> None:
        if self.parameter > 2.0:
            raise ValueError(f"parameter must be at most 2.0, got {self.parameter}")


@dataclasses.dataclass(slots=True)
class _SlottedLeafWithUnassignedField:
    parameter: float
    derived: float = dataclasses.field(init=False)


class _Container:
    def __init__(self) -> None:
        self.items = [_Leaf() for _ in range(3)]
        self.keyed = {"a": _Leaf(), "b": _Leaf()}
        self.raw_list = [montecarlo.MonteCarloParameter(2.0, spread=0.5)]
        self.raw_dict = {"c": montecarlo.MonteCarloParameter(3.0, spread=0.5)}


def _generate(parameter: object) -> object:
    mc = montecarlo.MonteCarloSimulation(
        [parameter], 1, simulation.InternalBallisticsSimulation
    )
    return mc.generate_scenario()[0]


def _assert_sampled(sample: float, nominal: montecarlo.MonteCarloParameter) -> None:
    assert type(sample) is float
    assert sample != float(nominal)
    assert isinstance(nominal, montecarlo.MonteCarloParameter)


def test_generate_scenario_randomizes_every_list_item() -> None:
    scenario = _generate(_Container())

    for leaf in scenario.items:
        assert not isinstance(leaf.value, montecarlo.MonteCarloParameter)
    assert not isinstance(scenario.raw_list[0], montecarlo.MonteCarloParameter)


def test_generate_scenario_randomizes_dictionary_values() -> None:
    scenario = _generate(_Container())

    for leaf in scenario.keyed.values():
        assert not isinstance(leaf.value, montecarlo.MonteCarloParameter)
    assert not isinstance(scenario.raw_dict["c"], montecarlo.MonteCarloParameter)


def test_generate_scenario_randomizes_a_tank_behind_a_propellant_line() -> None:
    temperature = montecarlo.MonteCarloParameter(293.15, spread=10.0)
    tank = factories.TankFactory.build(temperature=temperature)
    line = factories.PropellantLineFactory.build(tank=tank)

    scenario = _generate(line)

    _assert_sampled(scenario.tank.temperature, line.tank.temperature)


def test_generate_scenario_randomizes_the_setpoint_of_a_regulated_tank() -> None:
    setpoint_pressure = montecarlo.MonteCarloParameter(7.0e6, spread=1.0e5)
    regulator = factories.PressureRegulatorFactory.build(
        setpoint_pressure=setpoint_pressure
    )
    line = factories.PropellantLineFactory.build(
        tank=factories.RegulatedTankFactory.build(regulator=regulator)
    )

    tank = _generate(line).tank

    sampled_pressure = tank.regulator.setpoint_pressure
    _assert_sampled(sampled_pressure, regulator.setpoint_pressure)
    fresh_tank = factories.RegulatedTankFactory.build(
        regulator=factories.PressureRegulatorFactory.build(
            setpoint_pressure=sampled_pressure
        )
    )
    assert tank.get_state(line.initial_state) == fresh_tank.get_state(
        line.initial_state
    )


def test_generate_scenario_randomizes_the_pressurant_tank_two_tanks_share() -> None:
    initial_pressure = montecarlo.MonteCarloParameter(3.0e7, spread=1.0e6)
    pressurant_tank = factories.PressurantTankFactory.build(
        initial_pressure=initial_pressure
    )
    regulator = factories.PressureRegulatorFactory.build(supply=pressurant_tank)
    lines = [
        factories.PropellantLineFactory.build(
            name=name, tank=factories.RegulatedTankFactory.build(regulator=regulator)
        )
        for name in ("oxidizer", "fuel")
    ]

    sampled_pressurant_tanks = [line.tank.regulator.supply for line in _generate(lines)]

    assert sampled_pressurant_tanks[0] is sampled_pressurant_tanks[1]
    sampled_pressure = sampled_pressurant_tanks[0].initial_pressure
    _assert_sampled(sampled_pressure, initial_pressure)
    fresh_pressurant_tank = factories.PressurantTankFactory.build(
        initial_pressure=sampled_pressure
    )
    assert sampled_pressurant_tanks[0].get_state(
        0.1
    ) == fresh_pressurant_tank.get_state(0.1)


def test_generate_scenario_randomizes_the_ullage_of_a_regulated_tank() -> None:
    volume = montecarlo.MonteCarloParameter(0.01, spread=1.0e-4)
    regulator = factories.PressureRegulatorFactory.build(
        supply=factories.PressurantTankFactory.build()
    )
    line = factories.PropellantLineFactory.build(
        tank=factories.RegulatedTankFactory.build(volume=volume, regulator=regulator)
    )

    tank = _generate(line).tank

    fresh_tank = factories.RegulatedTankFactory.build(
        volume=tank.volume, regulator=regulator
    )
    expansion = tank.get_ullage_expansion(
        line.initial_state, mass_drained=1.0, time_step=0.01
    )
    fresh_expansion = fresh_tank.get_ullage_expansion(
        line.initial_state, mass_drained=1.0, time_step=0.01
    )
    assert expansion.initial_volume == fresh_expansion.initial_volume
    assert expansion.gas_mass == fresh_expansion.gas_mass


def test_generate_scenario_randomizes_the_loss_coefficient_of_a_line() -> None:
    loss_coefficient = montecarlo.MonteCarloParameter(10.0, spread=1.0)
    resistance = factories.QuadraticLossFactory.build(loss_coefficient=loss_coefficient)
    line = factories.PropellantLineFactory.build(resistance=resistance)

    scenario = _generate(line)

    _assert_sampled(
        scenario.resistance.loss_coefficient, line.resistance.loss_coefficient
    )


def test_generate_scenario_rejects_a_sample_that_fails_model_validation() -> None:
    parameter = montecarlo.MonteCarloParameter(
        1.0, spread=(3.0, 4.0), distribution="uniform"
    )
    leaf = _BoundedFrozenLeaf(parameter=parameter)

    with pytest.raises(ValueError, match="parameter must be at most 2.0"):
        _generate(leaf)


@pytest.mark.parametrize("leaf_class", [_FrozenSlottedLeaf, _FrozenLeaf])
def test_generate_scenario_randomizes_a_frozen_dataclass(leaf_class: type) -> None:
    leaf = leaf_class(parameter=montecarlo.MonteCarloParameter(1.0, spread=0.5))

    scenario = _generate(leaf)

    _assert_sampled(scenario.parameter, leaf.parameter)


def test_generate_scenario_skips_an_unassigned_slotted_field() -> None:
    leaf = _SlottedLeafWithUnassignedField(
        parameter=montecarlo.MonteCarloParameter(1.0, spread=0.5)
    )

    scenario = _generate(leaf)

    _assert_sampled(scenario.parameter, leaf.parameter)


def test_generate_scenario_walks_dictionary_cycles_once() -> None:
    container = _Container()
    container.links = {"left": container, "right": container}
    mc = montecarlo.MonteCarloSimulation(
        [container], 1, simulation.InternalBallisticsSimulation
    )

    scenario = mc.generate_scenario()[0]

    assert not isinstance(scenario.items[0].value, montecarlo.MonteCarloParameter)
    assert len(mc._object_store) < 100

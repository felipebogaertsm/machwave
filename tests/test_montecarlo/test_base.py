import dataclasses

import pytest

import machwave.models.feed_systems as feed_systems_models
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

    assert type(scenario.tank.temperature) is float
    assert scenario.tank.temperature != 293.15
    assert isinstance(line.tank.temperature, montecarlo.MonteCarloParameter)


def test_generate_scenario_randomizes_the_loss_coefficient_of_a_line() -> None:
    loss_coefficient = montecarlo.MonteCarloParameter(10.0, spread=1.0)
    resistance = feed_systems_models.QuadraticLoss(
        loss_coefficient=loss_coefficient, flow_area=1e-4
    )
    line = factories.PropellantLineFactory.build(resistance=resistance)

    scenario = _generate(line)

    assert type(scenario.resistance.loss_coefficient) is float
    assert scenario.resistance.loss_coefficient != 10.0
    assert isinstance(line.resistance.loss_coefficient, montecarlo.MonteCarloParameter)


@pytest.mark.parametrize("leaf_class", [_FrozenSlottedLeaf, _FrozenLeaf])
def test_generate_scenario_randomizes_a_frozen_dataclass(leaf_class: type) -> None:
    leaf = leaf_class(parameter=montecarlo.MonteCarloParameter(1.0, spread=0.5))

    scenario = _generate(leaf)

    assert type(scenario.parameter) is float
    assert scenario.parameter != 1.0
    assert isinstance(leaf.parameter, montecarlo.MonteCarloParameter)


def test_generate_scenario_walks_dictionary_cycles_once() -> None:
    container = _Container()
    container.links = {"left": container, "right": container}
    mc = montecarlo.MonteCarloSimulation(
        [container], 1, simulation.InternalBallisticsSimulation
    )

    scenario = mc.generate_scenario()[0]

    assert not isinstance(scenario.items[0].value, montecarlo.MonteCarloParameter)
    assert len(mc._object_store) < 100

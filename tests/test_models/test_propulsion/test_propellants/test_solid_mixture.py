import copy

import pytest

import machwave.models.propellants as propellants
import machwave.models.propellants.categories.base as propellant_base
import machwave.montecarlo as montecarlo
import machwave.simulation as simulation
from tests.factories import (
    AmmoniumPerchlorateComponentFactory,
    HydroxylTerminatedPolybutadieneComponentFactory,
)


def _build_components():
    return [
        AmmoniumPerchlorateComponentFactory.build(density=2000.0),
        HydroxylTerminatedPolybutadieneComponentFactory.build(density=1000.0),
    ]


def test_ideal_density_adds_the_component_volumes():
    mixture = propellants.SolidMixture(
        components=_build_components(), mass_fractions=[0.8, 0.2]
    )
    # 1 kg holds 0.8 / 2000 + 0.2 / 1000 = 6e-4 m^3
    assert mixture.ideal_density == pytest.approx(1.0 / 6e-4)


def test_cea_reactants_carry_the_mass_fractions_as_weight_percent():
    components = _build_components()
    mixture = propellants.SolidMixture(components=components, mass_fractions=[0.8, 0.2])
    assert mixture.to_cea_reactants() == [
        components[0].to_cea_dict(weight_percent=80.0),
        components[1].to_cea_dict(weight_percent=20.0),
    ]


@pytest.mark.parametrize(
    "mass_fractions, message",
    [
        ([1.0], "length must match"),
        ([], "length must match"),
        ([0.8, 0.1], "must sum to 1.0"),
        ([1.2, -0.2], "must be non-negative"),
    ],
)
def test_rejects_invalid_mass_fractions(mass_fractions, message):
    with pytest.raises(propellant_base.PropellantValidationError, match=message):
        propellants.SolidMixture(
            components=_build_components(), mass_fractions=mass_fractions
        )


def test_rejects_no_components():
    with pytest.raises(
        propellant_base.PropellantValidationError, match="at least one component"
    ):
        propellants.SolidMixture(components=[], mass_fractions=[])


def test_monte_carlo_samples_the_density_of_a_solid_propellant():
    components = _build_components()
    nominal = montecarlo.MonteCarloParameter(2000.0, spread=50.0)
    components[0].density = nominal
    propellant = propellants.SolidPropellant(
        name="AP/HTPB", components=components, mass_fractions=[0.8, 0.2]
    )

    driver = montecarlo.MonteCarloSimulation(
        parameters=[copy.deepcopy(propellant)],
        number_of_scenarios=1,
        simulation=simulation.InternalBallisticsSimulation,
    )
    (sample,) = driver.generate_scenario()

    sampled_density = sample.components[0].density
    assert not isinstance(sampled_density, montecarlo.MonteCarloParameter)
    # the mixture and the propellant share one component, so both see the sample
    assert sample.ideal_density == pytest.approx(
        1.0 / (0.8 / sampled_density + 0.2 / 1000.0)
    )


@pytest.mark.parametrize("attribute", ["components", "mass_fractions"])
def test_solid_propellant_composition_is_read_only(attribute):
    propellant = propellants.SolidPropellant(
        name="AP/HTPB", components=_build_components(), mass_fractions=[0.8, 0.2]
    )
    # a change here would not reach the mixture that gives the density
    with pytest.raises(TypeError):
        getattr(propellant, attribute)[0] = None
    with pytest.raises(AttributeError):
        setattr(propellant, attribute, [])

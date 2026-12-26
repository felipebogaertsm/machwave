import warnings

import pytest

import machwave.core.conversions as conversions
import machwave.models.propellants as propellants
import machwave.models.propellants.categories.base as propellant_base
from tests.factories import (
    AmmoniumPerchlorateComponentFactory,
    FuelComponentFactory,
    HybridPropellantFactory,
    HydroxylTerminatedPolybutadieneComponentFactory,
    OxidizerComponentFactory,
)


def _build_aluminum(role=propellants.ComponentRole.ADDITIVE):
    return propellants.PropellantComponent(
        name="Aluminum",
        role=role,
        density=2700.0,
        chemical_formula={"Al": 1},
        enthalpy=0.0,
    )


def _build_fluid_fuel_propellant():
    return HybridPropellantFactory.build(
        name="Ethanol/AP",
        fluid_component=FuelComponentFactory.build(),
        solid_components=[AmmoniumPerchlorateComponentFactory.build()],
    )


class TestComponents:
    def test_fluid_oxidizer_takes_a_solid_fuel(self):
        propellant = HybridPropellantFactory.build()
        assert propellant.mixture_type is propellants.MixtureType.HYBRID
        assert propellant.fluid_component.role is propellants.ComponentRole.OXIDIZER

    def test_fluid_fuel_takes_a_solid_oxidizer(self):
        propellant = _build_fluid_fuel_propellant()
        assert propellant.fluid_component.role is propellants.ComponentRole.FUEL

    def test_solid_takes_an_additive(self):
        propellant = HybridPropellantFactory.build(
            solid_components=[
                HydroxylTerminatedPolybutadieneComponentFactory.build(),
                _build_aluminum(),
            ],
            solid_mass_fractions=[0.8, 0.2],
        )
        # 1 kg of the solid holds 0.8 kg at 920 kg/m^3 and 0.2 kg at 2700 kg/m^3
        assert propellant.ideal_solid_density == pytest.approx(
            1.0 / (0.8 / 920.0 + 0.2 / 2700.0)
        )

    @pytest.mark.parametrize(
        "solid_components, solid_mass_fractions",
        [
            # same role as the fluid
            ([AmmoniumPerchlorateComponentFactory.build()], [1.0]),
            # both roles
            (
                [
                    HydroxylTerminatedPolybutadieneComponentFactory.build(),
                    AmmoniumPerchlorateComponentFactory.build(),
                ],
                [0.3, 0.7],
            ),
        ],
    )
    def test_rejects_solid_with_the_role_of_the_fluid(
        self, solid_components, solid_mass_fractions
    ):
        with pytest.raises(
            propellant_base.PropellantValidationError,
            match="solid component 'AP' has the role of the fluid component, oxidizer",
        ):
            HybridPropellantFactory.build(
                solid_components=solid_components,
                solid_mass_fractions=solid_mass_fractions,
            )

    def test_rejects_solid_of_additives_alone(self):
        with pytest.raises(
            propellant_base.PropellantValidationError,
            match="requires at least one solid fuel component",
        ):
            HybridPropellantFactory.build(solid_components=[_build_aluminum()])

    def test_rejects_empty_solid(self):
        with pytest.raises(
            propellant_base.PropellantValidationError,
            match="requires at least one solid fuel component",
        ):
            HybridPropellantFactory.build(solid_components=[], solid_mass_fractions=[])

    def test_rejects_additive_fluid(self):
        with pytest.raises(
            propellant_base.PropellantValidationError,
            match="fluid component must be an oxidizer or a fuel, got additive",
        ):
            HybridPropellantFactory.build(
                fluid_component=OxidizerComponentFactory.build(
                    role=propellants.ComponentRole.ADDITIVE
                )
            )

    @pytest.mark.parametrize(
        "solid_mass_fractions, message",
        [
            ([0.5, 0.5], "length must match"),
            ([0.9], "must sum to 1.0"),
            ([-1.0], "must be non-negative"),
        ],
    )
    def test_rejects_invalid_mass_fractions(self, solid_mass_fractions, message):
        with pytest.raises(propellant_base.PropellantValidationError, match=message):
            HybridPropellantFactory.build(solid_mass_fractions=solid_mass_fractions)


class TestRegressionRate:
    @pytest.mark.parametrize("mass_flux_imperial", [0.1, 0.2, 0.4])
    def test_matches_published_rate(self, mass_flux_imperial):
        """
        The factory holds the fit as published in g/(s-cm^2) and mm/s.

        Its source, Sutton & Biblarz, Rocket Propulsion Elements, gives the same fit
        as r = 0.104 G^0.681, in in/s and lb/(s-in^2).
        """
        mass_flux = (
            mass_flux_imperial / conversions.convert_mass_flux_metric_to_imperial(1.0)
        )
        published_rate = conversions.convert_inch_to_meter(
            0.104 * mass_flux_imperial**0.681
        )
        # both coefficients are rounded to three digits
        assert HybridPropellantFactory.build().get_regression_rate(
            mass_flux
        ) == pytest.approx(published_rate, rel=5e-3)

    @pytest.mark.parametrize("fluid_mass_flux", [37.0, 303.0])
    def test_warns_once_outside_the_range(self, fluid_mass_flux):
        propellant = HybridPropellantFactory.build()
        assert not propellant.is_fluid_mass_flux_in_range(fluid_mass_flux)
        with pytest.warns(
            UserWarning,
            match=rf"fluid mass flux {fluid_mass_flux} kg/\(s-m\^2\) is outside",
        ):
            regression_rate = propellant.get_regression_rate(fluid_mass_flux)
        assert regression_rate > 0.0
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            propellant.get_regression_rate(fluid_mass_flux)

    @pytest.mark.parametrize("fluid_mass_flux", [38.0, 100.0, 302.0])
    def test_does_not_warn_inside_the_range(self, fluid_mass_flux):
        propellant = HybridPropellantFactory.build(
            min_fluid_mass_flux=38.0, max_fluid_mass_flux=302.0
        )
        assert propellant.is_fluid_mass_flux_in_range(fluid_mass_flux)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            propellant.get_regression_rate(fluid_mass_flux)

    def test_is_zero_without_flow(self):
        propellant = HybridPropellantFactory.build()
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert propellant.get_regression_rate(0.0) == 0.0

    def test_rejects_negative_mass_flux(self):
        with pytest.raises(ValueError, match="fluid_mass_flux must be non-negative"):
            HybridPropellantFactory.build().get_regression_rate(-1.0)

    @pytest.mark.parametrize(
        "overrides, message",
        [
            ({"regression_rate_coefficient": 0.0}, "regression_rate_coefficient must"),
            ({"regression_rate_exponent": 0.0}, "regression_rate_exponent must"),
            ({"min_fluid_mass_flux": -1.0}, "fluid mass flux range must"),
            (
                {"min_fluid_mass_flux": 300.0, "max_fluid_mass_flux": 30.0},
                "fluid mass flux range must",
            ),
        ],
    )
    def test_rejects_invalid_coefficients(self, overrides, message):
        with pytest.raises(propellant_base.PropellantValidationError, match=message):
            HybridPropellantFactory.build(**overrides)


class TestEvaluate:
    def test_flame_temperature_matches_biliquid_of_the_same_components(self):
        """CEA sees reactants, so their phase changes only the declared enthalpy."""
        oxidizer = OxidizerComponentFactory.build()
        fuel = HydroxylTerminatedPolybutadieneComponentFactory.build()
        hybrid = HybridPropellantFactory.build(
            fluid_component=oxidizer, solid_components=[fuel]
        )
        biliquid = propellants.BiliquidPropellant(
            name="N2O/HTPB", components=[oxidizer, fuel]
        )
        for mixture_ratio in (4.0, 8.0):
            assert hybrid.evaluate(3e6, 4.0, mixture_ratio) == biliquid.evaluate(
                3e6, 4.0, mixture_ratio
            )

    def test_mixture_ratio_is_oxidizer_over_fuel_with_a_fluid_fuel(self):
        ethanol = FuelComponentFactory.build()
        ammonium_perchlorate = AmmoniumPerchlorateComponentFactory.build()
        hybrid = _build_fluid_fuel_propellant()
        biliquid = propellants.BiliquidPropellant(
            name="AP/Ethanol", components=[ammonium_perchlorate, ethanol]
        )
        assert hybrid.evaluate(3e6, 4.0, 3.0) == biliquid.evaluate(3e6, 4.0, 3.0)

    def test_solid_ingredients_reach_the_combustion_products(self):
        propellant = HybridPropellantFactory.build(
            solid_components=[
                HydroxylTerminatedPolybutadieneComponentFactory.build(),
                _build_aluminum(),
            ],
            solid_mass_fractions=[0.8, 0.2],
        )
        # only alumina can condense
        assert propellant.evaluate(3e6, 4.0, 6.0).qsi_chamber > 0.0
        assert HybridPropellantFactory.build().evaluate(3e6, 4.0, 6.0).qsi_chamber == 0

    def test_requires_a_mixture_ratio(self):
        with pytest.raises(ValueError, match="requires a mixture_ratio"):
            HybridPropellantFactory.build().evaluate(3e6)

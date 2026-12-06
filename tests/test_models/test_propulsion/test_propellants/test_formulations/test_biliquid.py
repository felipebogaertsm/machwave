import dataclasses
import warnings

import CoolProp.CoolProp as CP
import pytest

import machwave.core.conversions as conversions
import machwave.models.propellants as propellants_models
import machwave.models.propellants.components as propellant_components
import machwave.models.propellants.formulations.biliquid as biliquid_formulations
import machwave.services.cea as cea_service
from tests.factories import (
    BiliquidPropellantFactory,
    FuelComponentFactory,
    LiquidOxygenComponentFactory,
    OxidizerComponentFactory,
)
from tests.factories.propellants import CEA_NITROUS_OXIDE_GAS_HEAT_OF_FORMATION

# RocketCEA's "N2O_nbp" liquid card
_ROCKETCEA_NITROUS_OXIDE_NORMAL_BOILING_POINT_ENTHALPY = 14583.0  # [cal/mol]
_ROCKETCEA_NITROUS_OXIDE_NORMAL_BOILING_POINT_TEMPERATURE = 184.4  # [K]

_CHAMBER_PRESSURE = 3.26e6  # [Pa]
_EXPANSION_RATIO = 4.0  # [-]
_NITROUS_OXIDE_ETHANOL_MIXTURE_RATIO = 1.95  # [-]
_OXIDIZER_RICH_MIXTURE_RATIO = 4.0  # [-]
_TANK_TEMPERATURE = 300.0  # [K]
_COOLED_TANK_TEMPERATURE = 290.0  # [K]
_SINGLE_REACTANT_WEIGHT_PERCENT = 100.0  # [%]
_FUEL_ENTHALPY_STEP = 50000.0  # [J/mol]

# measured flame temperature drop from the 298.15 K gas to the 300 K liquid
_MEASURED_LIQUID_FLAME_TEMPERATURE_DROP = 78.4  # [K]


@pytest.fixture
def lox_ethanol_propellant() -> propellants_models.BiliquidPropellant:
    return propellants_models.BiliquidPropellant(
        name="LOX/Ethanol",
        components=[
            LiquidOxygenComponentFactory.build(),
            FuelComponentFactory.build(),
        ],
        oxidizer_to_fuel_ratio=2.5,
    )


class TestBiliquidEvaluateMixtureRatio:
    def test_default_uses_design_ratio(self, lox_ethanol_propellant):
        without_override = lox_ethanol_propellant.evaluate(chamber_pressure=3e6)
        with_design_explicit = lox_ethanol_propellant.evaluate(
            chamber_pressure=3e6,
            mixture_ratio=2.5,
        )
        assert without_override.adiabatic_flame_temperature == pytest.approx(
            with_design_explicit.adiabatic_flame_temperature
        )
        assert without_override.i_sp_frozen == pytest.approx(
            with_design_explicit.i_sp_frozen
        )

    def test_live_ratio_changes_properties(self, lox_ethanol_propellant):
        design = lox_ethanol_propellant.evaluate(chamber_pressure=3e6)
        off_design = lox_ethanol_propellant.evaluate(
            chamber_pressure=3e6,
            mixture_ratio=1.5,
        )
        assert design.adiabatic_flame_temperature != pytest.approx(
            off_design.adiabatic_flame_temperature
        )
        assert design.k_chamber != pytest.approx(off_design.k_chamber)
        assert design.k_exhaust != pytest.approx(off_design.k_exhaust)
        assert design.i_sp_frozen != pytest.approx(off_design.i_sp_frozen)
        assert design.i_sp_shifting != pytest.approx(off_design.i_sp_shifting)

    def test_design_attribute_unchanged_after_evaluate(self, lox_ethanol_propellant):
        lox_ethanol_propellant.evaluate(chamber_pressure=3e6, mixture_ratio=1.5)
        assert lox_ethanol_propellant.oxidizer_to_fuel_ratio == 2.5

    def test_nearby_mixture_ratios_share_cache_entry(self, lox_ethanol_propellant):
        quantization = lox_ethanol_propellant.MIXTURE_RATIO_QUANTIZATION
        first = lox_ethanol_propellant.evaluate(chamber_pressure=3e6, mixture_ratio=2.5)
        second = lox_ethanol_propellant.evaluate(
            chamber_pressure=3e6, mixture_ratio=2.5 + quantization / 4
        )
        assert second is first
        assert len(lox_ethanol_propellant._evaluation_cache) == 1

    def test_distinct_mixture_ratios_use_separate_cache_entries(
        self, lox_ethanol_propellant
    ):
        quantization = lox_ethanol_propellant.MIXTURE_RATIO_QUANTIZATION
        first = lox_ethanol_propellant.evaluate(chamber_pressure=3e6, mixture_ratio=2.5)
        second = lox_ethanol_propellant.evaluate(
            chamber_pressure=3e6, mixture_ratio=2.5 + 2 * quantization
        )
        assert second is not first
        assert len(lox_ethanol_propellant._evaluation_cache) == 2


def _biliquid_with_fuel_formula(
    fuel_formula: dict[str, int],
) -> propellants_models.BiliquidPropellant:
    return propellants_models.BiliquidPropellant(
        name="PROBE",
        components=[
            LiquidOxygenComponentFactory.build(),
            FuelComponentFactory.build(name="FUEL", chemical_formula=fuel_formula),
        ],
        oxidizer_to_fuel_ratio=2.5,
    )


class TestBiliquidCondensedPhase:
    def test_gaseous_only_propellant_reports_no_condensed_phase(
        self, lox_ethanol_propellant
    ):
        assert lox_ethanol_propellant.has_condensed_phase is False

    def test_metal_component_reports_condensed_phase(self):
        propellant = _biliquid_with_fuel_formula({"Al": 1})
        assert propellant.has_condensed_phase is True

    def test_element_matching_is_case_insensitive(self):
        # "cl" must classify as the gaseous-only element Cl.
        propellant = _biliquid_with_fuel_formula({"cl": 1, "h": 1})
        assert propellant.has_condensed_phase is False

    def test_service_inherits_no_condensed_phase_flag(self, lox_ethanol_propellant):
        assert (
            lox_ethanol_propellant.thermochemical_service.has_condensed_phase is False
        )


def _nitrous_oxide_ethanol(
    oxidizer: propellant_components.PropellantComponent,
    fuel: propellant_components.PropellantComponent | None = None,
) -> propellants_models.BiliquidPropellant:
    return propellants_models.BiliquidPropellant(
        name="N2O/Ethanol",
        components=[oxidizer, fuel or FuelComponentFactory.build()],
        oxidizer_to_fuel_ratio=_NITROUS_OXIDE_ETHANOL_MIXTURE_RATIO,
    )


def _flame_temperature(propellant: propellants_models.BiliquidPropellant) -> float:
    return propellant.evaluate(
        _CHAMBER_PRESSURE, _EXPANSION_RATIO
    ).adiabatic_flame_temperature


class TestBiliquidReactantCards:
    def test_bundled_lox_lh2_matches_rocketcea_built_in_cards(self):
        built_in = cea_service.create_cea_service(
            oxidizer_name="LOX", fuel_name="LH2", oxidizer_to_fuel_ratio=6.0
        )
        # the card writes the enthalpy to 0.1 cal/mol, far below what moves the flame
        assert _flame_temperature(biliquid_formulations.LOX_LH2_6_0) == pytest.approx(
            built_in.evaluate(
                _CHAMBER_PRESSURE, _EXPANSION_RATIO
            ).adiabatic_flame_temperature,
            rel=1e-6,
        )

    def test_ethanol_factory_matches_rocketcea_built_in_card(self):
        oxidizer = OxidizerComponentFactory.build(initial_temperature=_TANK_TEMPERATURE)
        built_in = cea_service.create_cea_service(
            oxidizer_name="N2O_L",
            oxidizer_card_string=cea_service.generate_card_string(
                [oxidizer.to_cea_dict(weight_percent=_SINGLE_REACTANT_WEIGHT_PERCENT)],
                reactant_type=cea_service.ReactantType.OXIDIZER,
            ),
            fuel_name="Ethanol",
            oxidizer_to_fuel_ratio=_NITROUS_OXIDE_ETHANOL_MIXTURE_RATIO,
        )
        # the card writes the enthalpy to 0.1 cal/mol, far below what moves the flame
        assert _flame_temperature(_nitrous_oxide_ethanol(oxidizer)) == pytest.approx(
            built_in.evaluate(
                _CHAMBER_PRESSURE, _EXPANSION_RATIO
            ).adiabatic_flame_temperature,
            rel=1e-6,
        )

    def test_liquid_nitrous_oxide_burns_cooler_than_the_gas(self):
        gas = dataclasses.replace(
            OxidizerComponentFactory.build(),
            name="N2O",
            enthalpy=CEA_NITROUS_OXIDE_GAS_HEAT_OF_FORMATION,
        )
        liquid = OxidizerComponentFactory.build(initial_temperature=_TANK_TEMPERATURE)

        gas_properties = _nitrous_oxide_ethanol(gas).evaluate(
            _CHAMBER_PRESSURE, _EXPANSION_RATIO
        )
        liquid_properties = _nitrous_oxide_ethanol(liquid).evaluate(
            _CHAMBER_PRESSURE, _EXPANSION_RATIO
        )

        temperature_drop = (
            gas_properties.adiabatic_flame_temperature
            - liquid_properties.adiabatic_flame_temperature
        )
        # the reference is written to 0.1 K
        assert temperature_drop == pytest.approx(
            _MEASURED_LIQUID_FLAME_TEMPERATURE_DROP, abs=0.05
        )
        assert liquid_properties.i_sp_frozen < gas_properties.i_sp_frozen

    def test_flame_temperature_follows_mixture_ratio(self):
        propellant = _nitrous_oxide_ethanol(OxidizerComponentFactory.build())
        at_design_mixture_ratio = propellant.evaluate(
            _CHAMBER_PRESSURE, _EXPANSION_RATIO
        )
        at_oxidizer_rich_mixture_ratio = propellant.evaluate(
            _CHAMBER_PRESSURE,
            _EXPANSION_RATIO,
            mixture_ratio=_OXIDIZER_RICH_MIXTURE_RATIO,
        )
        assert (
            at_oxidizer_rich_mixture_ratio.adiabatic_flame_temperature
            > at_design_mixture_ratio.adiabatic_flame_temperature
        )

    def test_flame_temperature_follows_component_enthalpy(self):
        oxidizer = OxidizerComponentFactory.build()
        fuel = FuelComponentFactory.build()
        richer_fuel = dataclasses.replace(
            fuel, enthalpy=fuel.enthalpy + _FUEL_ENTHALPY_STEP
        )
        assert _flame_temperature(
            _nitrous_oxide_ethanol(oxidizer, richer_fuel)
        ) > _flame_temperature(_nitrous_oxide_ethanol(oxidizer, fuel))


class TestFromSaturatedLiquid:
    def test_matches_rocketcea_normal_boiling_point_card(self):
        component = OxidizerComponentFactory.build(
            initial_temperature=_ROCKETCEA_NITROUS_OXIDE_NORMAL_BOILING_POINT_TEMPERATURE
        )
        # measured 102 J/mol apart. The liquid and gas cards differ by 10 kJ/mol
        assert component.enthalpy == pytest.approx(
            conversions.convert_cal_per_mol_to_joules_per_mol(
                _ROCKETCEA_NITROUS_OXIDE_NORMAL_BOILING_POINT_ENTHALPY
            ),
            abs=200.0,
        )

    def test_density_and_temperature_follow_the_tank(self):
        component = OxidizerComponentFactory.build(
            initial_temperature=_TANK_TEMPERATURE
        )
        # the same CoolProp call, so only round-off remains
        assert component.density == pytest.approx(
            CP.PropsSI("D", "T", _TANK_TEMPERATURE, "Q", 0, "NitrousOxide")
        )
        assert component.initial_temperature == _TANK_TEMPERATURE

    def test_enthalpy_drops_as_liquid_cools(self):
        warm = OxidizerComponentFactory.build(initial_temperature=_TANK_TEMPERATURE)
        cold = OxidizerComponentFactory.build(
            initial_temperature=_COOLED_TANK_TEMPERATURE
        )
        assert cold.enthalpy < warm.enthalpy

    @pytest.mark.parametrize("temperature", [150.0, 309.6, 320.0])
    def test_rejects_temperature_outside_saturation_range(self, temperature):
        with pytest.raises(ValueError, match="saturated-liquid temperature"):
            OxidizerComponentFactory.build(initial_temperature=temperature)


class _FallbackService:
    """Stands in for the CEA service, reporting the same fallbacks at every call."""

    def __init__(self, fallbacks: frozenset[cea_service.CEAFallback]):
        self.fallbacks = fallbacks

    def evaluate(
        self,
        chamber_pressure: float,
        expansion_ratio: float,
        mixture_ratio: float | None = None,
    ) -> cea_service.CEAEvaluation:
        return cea_service.CEAEvaluation(
            adiabatic_flame_temperature=3000.0,
            chamber_molecular_weight=0.025,
            chamber_isentropic_exponent=1.2,
            exhaust_molecular_weight=0.025,
            exhaust_isentropic_exponent=1.25,
            frozen_specific_impulse=240.0,
            shifting_specific_impulse=250.0,
            chamber_condensed_phase_content=0.0,
            exhaust_condensed_phase_content=0.0,
            fallbacks=self.fallbacks,
        )


class TestThermochemicalFallbackWarnings:
    def test_each_fallback_warns_once_per_propellant(self):
        fallbacks = frozenset(
            {
                cea_service.CEAFallback.EXHAUST_ISENTROPIC_EXPONENT_FROM_THROAT,
                cea_service.CEAFallback.CONDENSED_PHASE_CONTENT_SET_TO_ZERO,
            }
        )
        propellant = BiliquidPropellantFactory.build()
        propellant.thermochemical_service = _FallbackService(fallbacks)  # type: ignore[misc]

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            for chamber_pressure in (1e6, 2e6, 3e6):
                propellant.evaluate(chamber_pressure, _EXPANSION_RATIO)

        assert sorted(str(warning.message) for warning in caught) == sorted(
            f"{propellant.name}: {fallback.value}." for fallback in fallbacks
        )

    def test_another_propellant_warns_again(self):
        fallbacks = frozenset(
            {cea_service.CEAFallback.FROZEN_SPECIFIC_IMPULSE_FROM_SHIFTING}
        )
        first, second = (BiliquidPropellantFactory.build() for _ in range(2))
        for propellant in (first, second):
            propellant.thermochemical_service = _FallbackService(fallbacks)  # type: ignore[misc]

        for propellant in (first, second):
            with pytest.warns(UserWarning, match="no frozen specific impulse"):
                propellant.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

    def test_evaluation_maps_onto_the_thermochemical_properties(self):
        propellant = BiliquidPropellantFactory.build()
        propellant.thermochemical_service = _FallbackService(frozenset())  # type: ignore[misc]

        properties = propellant.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert properties == propellants_models.ThermochemicalProperties(
            k_chamber=1.2,
            k_exhaust=1.25,
            adiabatic_flame_temperature=3000.0,
            molecular_weight_chamber=0.025,
            molecular_weight_exhaust=0.025,
            i_sp_frozen=240.0,
            i_sp_shifting=250.0,
            qsi_chamber=0.0,
            qsi_exhaust=0.0,
        )

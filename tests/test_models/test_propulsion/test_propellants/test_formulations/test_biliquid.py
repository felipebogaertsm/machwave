import dataclasses

import CoolProp.CoolProp as CP
import pytest

import machwave.core.conversions as conversions
import machwave.models.propellants as propellants_models
import machwave.models.propellants.components as propellant_components
import machwave.models.propellants.formulations.biliquid as biliquid_formulations
import machwave.models.propellants.formulations.saturated_liquids as saturated_liquids
import machwave.services.cea as cea_service
from tests.factories import (
    FuelComponentFactory,
    LiquidOxygenComponentFactory,
    OxidizerComponentFactory,
)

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
_OXIDIZER_ENTHALPY_CHANGE = -1000.0  # [J/mol]

# measured flame temperature drop per J/mol of oxidizer enthalpy, 300 K to 290 K
_FLAME_TEMPERATURE_PER_OXIDIZER_ENTHALPY = 7.6e-3  # [K/(J/mol)]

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
            built_in.get_adiabatic_flame_temperature(_CHAMBER_PRESSURE), rel=1e-6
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
            built_in.get_adiabatic_flame_temperature(_CHAMBER_PRESSURE), rel=1e-6
        )

    def test_liquid_nitrous_oxide_burns_cooler_than_the_gas(self):
        gas = dataclasses.replace(
            OxidizerComponentFactory.build(),
            name="N2O",
            enthalpy=saturated_liquids.NITROUS_OXIDE_GAS_HEAT_OF_FORMATION,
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


class TestBiliquidEvaluateOxidizerEnthalpyChange:
    def test_flame_temperature_follows_the_cooled_liquid(self):
        warm = OxidizerComponentFactory.build(initial_temperature=_TANK_TEMPERATURE)
        cold = OxidizerComponentFactory.build(
            initial_temperature=_COOLED_TANK_TEMPERATURE
        )
        propellant = _nitrous_oxide_ethanol(warm)

        shifted = propellant.evaluate(
            _CHAMBER_PRESSURE,
            _EXPANSION_RATIO,
            oxidizer_enthalpy_change=cold.enthalpy - warm.enthalpy,
        )

        # the change is quantized to within half a step of the cold card's
        quantization_error = propellant.OXIDIZER_ENTHALPY_QUANTIZATION / 2
        assert shifted.adiabatic_flame_temperature == pytest.approx(
            _flame_temperature(_nitrous_oxide_ethanol(cold)),
            abs=quantization_error * _FLAME_TEMPERATURE_PER_OXIDIZER_ENTHALPY,
        )
        assert shifted.adiabatic_flame_temperature < _flame_temperature(propellant)

    def test_change_under_half_a_step_keeps_the_component_card(self):
        propellant = _nitrous_oxide_ethanol(OxidizerComponentFactory.build())
        quantization = propellant.OXIDIZER_ENTHALPY_QUANTIZATION

        assert propellant.evaluate(
            _CHAMBER_PRESSURE,
            _EXPANSION_RATIO,
            oxidizer_enthalpy_change=quantization / 4,
        ) is propellant.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

    def test_changes_within_a_step_share_a_card(self):
        propellant = _nitrous_oxide_ethanol(OxidizerComponentFactory.build())
        quantization = propellant.OXIDIZER_ENTHALPY_QUANTIZATION

        first = propellant.evaluate(
            _CHAMBER_PRESSURE,
            _EXPANSION_RATIO,
            oxidizer_enthalpy_change=_OXIDIZER_ENTHALPY_CHANGE,
        )
        second = propellant.evaluate(
            _CHAMBER_PRESSURE,
            _EXPANSION_RATIO,
            oxidizer_enthalpy_change=_OXIDIZER_ENTHALPY_CHANGE + quantization / 4,
        )
        assert second is first


class TestBuildNitrousOxide:
    def test_matches_rocketcea_normal_boiling_point_card(self):
        component = saturated_liquids.build_nitrous_oxide(
            _ROCKETCEA_NITROUS_OXIDE_NORMAL_BOILING_POINT_TEMPERATURE
        )
        # measured 102 J/mol apart. The liquid and gas cards differ by 10 kJ/mol
        assert component.enthalpy == pytest.approx(
            conversions.convert_cal_per_mol_to_joules_per_mol(
                _ROCKETCEA_NITROUS_OXIDE_NORMAL_BOILING_POINT_ENTHALPY
            ),
            abs=200.0,
        )

    def test_density_and_state_follow_temperature(self):
        component = saturated_liquids.build_nitrous_oxide(_TANK_TEMPERATURE)
        # the same CoolProp call, so only round-off remains
        assert component.density == pytest.approx(
            CP.PropsSI("D", "T", _TANK_TEMPERATURE, "Q", 0, "NitrousOxide")
        )
        assert component.initial_temperature == _TANK_TEMPERATURE
        assert component.chemical_formula == {"N": 2, "O": 1}
        assert component.role == propellant_components.ComponentRole.OXIDIZER

    def test_enthalpy_drops_as_liquid_cools(self):
        warm = saturated_liquids.build_nitrous_oxide(_TANK_TEMPERATURE)
        cold = saturated_liquids.build_nitrous_oxide(_COOLED_TANK_TEMPERATURE)
        assert cold.enthalpy < warm.enthalpy

    @pytest.mark.parametrize("temperature", [150.0, 309.6, 320.0])
    def test_rejects_temperature_outside_saturation_range(self, temperature):
        with pytest.raises(ValueError, match="saturated-liquid temperature"):
            saturated_liquids.build_nitrous_oxide(temperature)

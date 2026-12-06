"""
Tests for RocketCEAService and create_cea_service factory function.

Tests all three ways of creating/using the service:
1. Via factory with solid propellant
2. Via factory with biliquid propellant
3. Direct instantiation with CEA_Obj

Also validates that returned parameter values are physically reasonable.
"""

import pytest

import machwave.core.conversions as conversions
import machwave.models.propellants.properties as propellant_properties

# the service module raises on import without rocketcea
rocketcea_cea_obj = pytest.importorskip("rocketcea.cea_obj")

import machwave.services.cea as cea_service  # noqa: E402

FOUR_DECIMAL_REFERENCE_TOLERANCE = 5e-5
TWO_DECIMAL_REFERENCE_TOLERANCE = 5e-3
FIVE_DECIMAL_MOLECULAR_WEIGHT_TOLERANCE = 5e-6
_CHAMBER_PRESSURE = 5e6
_EXPANSION_RATIO = 8.0
_CHAMBER_PRESSURE_PSI = conversions.convert_pa_to_psi(_CHAMBER_PRESSURE)


def _kno3_sucrose_card(kno3_percent: float) -> str:
    return cea_service.generate_card_string(
        [
            {
                "name": "KNO3",
                "formula": {"K": 1.0, "N": 1.0, "O": 3.0},
                "weight_percent": kno3_percent,
                "heat_of_formation": -118200.0,
                "temperature": 298.15,
                "density": 2.109,
            },
            {
                "name": "Sucrose",
                "formula": {"C": 12.0, "H": 22.0, "O": 11.0},
                "weight_percent": 100.0 - kno3_percent,
                "heat_of_formation": -531900.0,
                "temperature": 298.15,
                "density": 1.587,
            },
        ]
    )


class TestCreateCEAServiceSolidPropellant:
    """Test creating service via factory with solid propellant."""

    def test_standard_solid_propellant(self):
        """Test factory with standard solid propellant."""
        service = cea_service.create_cea_service(propellant_name="AP")

        assert service is not None
        assert isinstance(service, cea_service.RocketCEAService)
        assert service.cea_obj is not None
        assert service.oxidizer_to_fuel_ratio is None

        # Test property values
        chamber_pressure = 3e6
        expansion_ratio = 8.0

        evaluation = service.evaluate(chamber_pressure, expansion_ratio)

        temp = evaluation.adiabatic_flame_temperature
        assert 2000 < temp < 4000, f"Unexpected temperature: {temp} K"

        mw_c = evaluation.chamber_molecular_weight
        k_c = evaluation.chamber_isentropic_exponent
        assert 0.01 < mw_c < 0.1, f"Unexpected chamber MW: {mw_c} kg/mol"
        assert 1.0 < k_c < 1.5, f"Unexpected chamber k: {k_c}"

        mw_e = evaluation.exhaust_molecular_weight
        k_e = evaluation.exhaust_isentropic_exponent
        assert 0.01 < mw_e < 0.1, f"Unexpected exhaust MW: {mw_e} kg/mol"
        assert 1.0 < k_e < 1.5, f"Unexpected exit k: {k_e}"

        isp_f = evaluation.frozen_specific_impulse
        isp_s = evaluation.shifting_specific_impulse
        assert 150 < isp_f < 400, f"Unexpected frozen Isp: {isp_f} s"
        assert 150 < isp_s < 400, f"Unexpected shifting Isp: {isp_s} s"

        qsi_c = evaluation.chamber_condensed_phase_content
        qsi_e = evaluation.exhaust_condensed_phase_content
        chamber_low, chamber_high = propellant_properties.VALIDATION_BOUNDS[
            "qsi_chamber"
        ]
        exhaust_low, exhaust_high = propellant_properties.VALIDATION_BOUNDS[
            "qsi_exhaust"
        ]
        assert chamber_low <= qsi_c <= chamber_high, f"Unexpected chamber qsi: {qsi_c}"
        assert exhaust_low <= qsi_e <= exhaust_high, f"Unexpected exhaust qsi: {qsi_e}"

    def test_custom_solid_propellant(self):
        """Test factory with custom solid propellant card."""
        card = cea_service.generate_card_string(
            [
                {
                    "name": "KNO3",
                    "formula": {"K": 1.0, "N": 1.0, "O": 3.0},
                    "weight_percent": 65.0,
                    "heat_of_formation": -118200.0,
                    "temperature": 298.15,
                    "density": 2.109,
                },
                {
                    "name": "Sucrose",
                    "formula": {"C": 12.0, "H": 22.0, "O": 11.0},
                    "weight_percent": 35.0,
                    "heat_of_formation": -531900.0,
                    "temperature": 298.15,
                    "density": 1.587,
                },
            ]
        )

        service = cea_service.create_cea_service(
            propellant_name="TEST_KNSU_SERVICE", card_string=card
        )

        assert isinstance(service, cea_service.RocketCEAService)

        # Validate KNSU properties
        chamber_pressure = 3e6
        expansion_ratio = 8.0

        evaluation = service.evaluate(chamber_pressure, expansion_ratio)

        temp = evaluation.adiabatic_flame_temperature
        # KNSU typically 1600-1800 K
        assert 1500 < temp < 2000, f"KNSU temp out of range: {temp} K"

        mw_c = evaluation.chamber_molecular_weight
        k_c = evaluation.chamber_isentropic_exponent
        # KNSU has relatively high MW due to condensed species
        assert 0.035 < mw_c < 0.045, f"KNSU MW out of range: {mw_c} kg/mol"
        assert 1.1 < k_c < 1.2, f"KNSU k out of range: {k_c}"

        assert evaluation.fallbacks == {
            cea_service.CEAFallback.FROZEN_SPECIFIC_IMPULSE_FROM_SHIFTING
        }
        isp_f = evaluation.frozen_specific_impulse
        # KNSU typical Isp 150-170 s
        assert 140 < isp_f < 180, f"KNSU Isp out of range: {isp_f} s"

        qsi_c = evaluation.chamber_condensed_phase_content
        # KNSU has significant condensed phase (K2CO3)
        assert qsi_c > 0.2, f"KNSU should have significant condensed phase: {qsi_c}"


class TestCreateCEAServiceBiliquidPropellant:
    """Test creating service via factory with biliquid propellant."""

    def test_standard_biliquid_propellant(self):
        """Test factory with standard biliquid propellant."""
        service = cea_service.create_cea_service(
            oxidizer_name="LOX", fuel_name="RP1", oxidizer_to_fuel_ratio=2.5
        )

        assert isinstance(service, cea_service.RocketCEAService)
        assert service.oxidizer_to_fuel_ratio == 2.5

        # Validate LOX/RP1 properties
        chamber_pressure = 3e6
        expansion_ratio = 8.0

        evaluation = service.evaluate(chamber_pressure, expansion_ratio)

        temp = evaluation.adiabatic_flame_temperature
        # LOX/RP1 typically 3400-3700 K
        assert 3200 < temp < 3800, f"LOX/RP1 temp out of range: {temp} K"

        mw_c = evaluation.chamber_molecular_weight
        k_c = evaluation.chamber_isentropic_exponent
        # LOX/RP1 MW around 22-24 g/mol
        assert 0.020 < mw_c < 0.030, f"LOX/RP1 MW out of range: {mw_c} kg/mol"
        assert 1.1 < k_c < 1.2, f"LOX/RP1 k out of range: {k_c}"

        isp_f = evaluation.frozen_specific_impulse
        isp_s = evaluation.shifting_specific_impulse
        # LOX/RP1 typical Isp 280-320 s
        assert 270 < isp_f < 330, f"LOX/RP1 Isp out of range: {isp_f} s"
        assert 280 < isp_s < 340, f"LOX/RP1 shifting Isp out of range: {isp_s} s"

    def test_lox_lh2_high_performance(self):
        """Test LOX/LH2 high-performance propellant."""
        service = cea_service.create_cea_service(
            oxidizer_name="LOX",
            fuel_name="LH2",
            oxidizer_to_fuel_ratio=5.5,  # Near optimal O/F
        )

        chamber_pressure = 3e6
        expansion_ratio = 8.0

        evaluation = service.evaluate(chamber_pressure, expansion_ratio)

        temp = evaluation.adiabatic_flame_temperature
        # LOX/LH2 lower temp than LOX/RP1
        assert 2500 < temp < 3500, f"LOX/LH2 temp out of range: {temp} K"

        mw_c = evaluation.chamber_molecular_weight
        k_c = evaluation.chamber_isentropic_exponent
        # LOX/LH2 has very low MW (mostly H2O)
        assert 0.010 < mw_c < 0.020, f"LOX/LH2 MW out of range: {mw_c} kg/mol"
        assert 1.10 < k_c < 1.30, f"LOX/LH2 k out of range: {k_c}"

        isp_f = evaluation.frozen_specific_impulse
        # LOX/LH2 highest Isp of chemical propellants
        assert 380 < isp_f < 450, f"LOX/LH2 Isp out of range: {isp_f} s"

    def test_custom_oxidizer_and_fuel(self):
        """Test factory with custom oxidizer and fuel."""
        ox_card = """name CustomN2O4  N 2 O 4  wt%=100.0
h,cal=-4676.0  t(k)=298.15  rho,g/cc=1.443"""

        fuel_card = """name CustomMMH  C 1 H 6 N 2  wt%=100.0
h,cal=12800.0  t(k)=298.15  rho,g/cc=0.866"""

        service = cea_service.create_cea_service(
            oxidizer_name="CUSTOM_N2O4_TEST_2",
            oxidizer_card_string=ox_card,
            fuel_name="CUSTOM_MMH_TEST_2",
            fuel_card_string=fuel_card,
            oxidizer_to_fuel_ratio=1.65,
        )

        assert isinstance(service, cea_service.RocketCEAService)
        assert service.oxidizer_to_fuel_ratio == 1.65

        # Validate properties are reasonable
        chamber_pressure = 3e6
        temp = service.evaluate(chamber_pressure, 8.0).adiabatic_flame_temperature
        # N2O4/MMH typically ~2300-2800 K
        assert 2200 < temp < 2900, f"Custom propellant temp out of range: {temp} K"


class TestDirectRocketCEAServiceInstantiation:
    """Test direct instantiation of RocketCEAService with CEA_Obj."""

    def test_direct_instantiation_solid(self):
        """Test direct instantiation with solid propellant CEA_Obj."""
        # Manually create CEA object
        cea_obj = rocketcea_cea_obj.CEA_Obj(propName="AP")

        # Direct instantiation
        service = cea_service.RocketCEAService(
            cea_obj=cea_obj, oxidizer_to_fuel_ratio=None
        )

        assert isinstance(service, cea_service.RocketCEAService)
        assert service.cea_obj is cea_obj
        assert service.oxidizer_to_fuel_ratio is None

        # Verify it works
        temp = service.evaluate(3e6, 8.0).adiabatic_flame_temperature
        assert temp > 2000

    def test_direct_instantiation_biliquid(self):
        """Test direct instantiation with biliquid CEA_Obj."""
        # Manually create CEA object for biliquid
        cea_obj = rocketcea_cea_obj.CEA_Obj(oxName="LOX", fuelName="RP1")

        # Direct instantiation with O/F ratio
        service = cea_service.RocketCEAService(
            cea_obj=cea_obj, oxidizer_to_fuel_ratio=2.5
        )

        assert isinstance(service, cea_service.RocketCEAService)
        assert service.cea_obj is cea_obj
        assert service.oxidizer_to_fuel_ratio == 2.5

        # Verify it works
        temp = service.evaluate(3e6, 8.0).adiabatic_flame_temperature
        assert 3200 < temp < 3800

    def test_direct_instantiation_custom_propellant(self):
        """Test direct instantiation after manual propellant registration."""
        from rocketcea.cea_obj import add_new_propellant

        # Manually register propellant
        card = cea_service.generate_card_string(
            [
                {
                    "name": "TestComp",
                    "formula": {"K": 1.0, "N": 1.0, "O": 3.0},
                    "weight_percent": 100.0,
                    "heat_of_formation": -118200.0,
                    "temperature": 298.15,
                    "density": 2.109,
                }
            ]
        )
        add_new_propellant("MANUAL_REG_TEST", card)

        # Manually create CEA object
        cea_obj = rocketcea_cea_obj.CEA_Obj(propName="MANUAL_REG_TEST")

        # Direct instantiation
        service = cea_service.RocketCEAService(cea_obj=cea_obj)

        assert isinstance(service, cea_service.RocketCEAService)
        # KNO3 alone won't burn, so CEA may return 0 or low temp
        # Just check service was created successfully
        assert service.cea_obj is not None


class TestServiceParameterValidation:
    """Test that service returns physically reasonable parameter values."""

    @pytest.fixture
    def lox_rp1_service(self):
        """LOX/RP1 service fixture."""
        return cea_service.create_cea_service(
            oxidizer_name="LOX", fuel_name="RP1", oxidizer_to_fuel_ratio=2.5
        )

    def test_temperature_pressure_relationship(self, lox_rp1_service):
        """Test that temperature increases with pressure."""
        pressures = [1e6, 3e6, 7e6]
        temps = [
            lox_rp1_service.evaluate(p, 8.0).adiabatic_flame_temperature
            for p in pressures
        ]

        # Temperature should increase with pressure
        assert temps[1] > temps[0], "Temp should increase with pressure"
        assert temps[2] > temps[1], "Temp should increase with pressure"

    def test_isp_expansion_ratio_relationship(self, lox_rp1_service):
        """Test that Isp increases with expansion ratio."""
        expansion_ratios = [4.0, 8.0, 16.0]
        isps = [
            lox_rp1_service.evaluate(3e6, eps).frozen_specific_impulse
            for eps in expansion_ratios
        ]

        # Isp should increase with expansion ratio
        assert isps[1] > isps[0], "Isp should increase with expansion ratio"
        assert isps[2] > isps[1], "Isp should increase with expansion ratio"

        # Isp gains should diminish (law of diminishing returns)
        gain_1 = isps[1] - isps[0]
        gain_2 = isps[2] - isps[1]
        assert gain_2 < gain_1, "Isp gains should diminish with higher expansion"

    def test_frozen_vs_shifting_isp(self, lox_rp1_service):
        """Test relationship between frozen and shifting Isp."""
        chamber_pressure = 3e6
        expansion_ratio = 8.0

        evaluation = lox_rp1_service.evaluate(chamber_pressure, expansion_ratio)
        isp_frozen = evaluation.frozen_specific_impulse
        isp_shifting = evaluation.shifting_specific_impulse

        # Shifting should be >= frozen (equilibrium allows more expansion)
        assert isp_shifting >= isp_frozen, "Shifting Isp should be >= frozen Isp"

        # Difference should be reasonable (typically 5-10%)
        diff_pct = (isp_shifting - isp_frozen) / isp_frozen * 100
        assert 0 <= diff_pct <= 20, f"Isp difference too large: {diff_pct:.1f}%"

    def test_chamber_vs_exhaust_properties(self, lox_rp1_service):
        """Test relationship between chamber and exhaust properties."""
        chamber_pressure = 3e6
        expansion_ratio = 8.0

        evaluation = lox_rp1_service.evaluate(chamber_pressure, expansion_ratio)
        mw_c = evaluation.chamber_molecular_weight
        mw_e = evaluation.exhaust_molecular_weight
        k_c = evaluation.chamber_isentropic_exponent
        k_e = evaluation.exhaust_isentropic_exponent

        # Molecular weights should be similar (within 20%)
        mw_diff_pct = abs(mw_e - mw_c) / mw_c * 100
        assert mw_diff_pct < 20, f"MW difference too large: {mw_diff_pct:.1f}%"

        # Exit k typically higher due to frozen composition
        assert k_e >= k_c * 0.95, "Exit k should be similar or higher"

    def test_parameter_consistency_across_calls(self, lox_rp1_service):
        """Test that repeated calls return consistent values."""
        chamber_pressure = 3e6

        temps = [
            lox_rp1_service.evaluate(chamber_pressure, 8.0).adiabatic_flame_temperature
            for _ in range(5)
        ]

        # All calls should return identical values
        assert all(abs(t - temps[0]) < 0.01 for t in temps), "Results not consistent"


class RecordingCEA:
    """Stands in for `CEA_Obj`, recording each call with its keyword arguments."""

    adiabatic_flame_temperature_rankine = 5400.0
    chamber_molecular_weight_g_per_mol = 25.0
    chamber_isentropic_exponent = 1.20
    frozen_exit_molecular_weight_g_per_mol = 25.0
    equilibrium_exit_molecular_weight_g_per_mol = 26.0
    throat_molecular_weight_g_per_mol = 25.5
    throat_isentropic_exponent = 1.18
    shifting_specific_impulse = 250.0

    def __init__(
        self,
        *,
        frozen_exit_isentropic_exponent: float = 1.25,
        equilibrium_exit_isentropic_exponent: float = 1.22,
        frozen_specific_impulse: float = 240.0,
        species_mass_fractions: tuple[dict, dict] | Exception = ({}, {}),
    ):
        self.frozen_exit_isentropic_exponent = frozen_exit_isentropic_exponent
        self.equilibrium_exit_isentropic_exponent = equilibrium_exit_isentropic_exponent
        self.frozen_specific_impulse = frozen_specific_impulse
        self.species_mass_fractions = species_mass_fractions
        self.calls: list[tuple[str, dict]] = []

    def get_Tcomb(self, **kwargs) -> float:
        self.calls.append(("get_Tcomb", kwargs))
        return self.adiabatic_flame_temperature_rankine

    def get_Chamber_MolWt_gamma(self, **kwargs) -> tuple[float, float]:
        self.calls.append(("get_Chamber_MolWt_gamma", kwargs))
        return self.chamber_molecular_weight_g_per_mol, self.chamber_isentropic_exponent

    def get_exit_MolWt_gamma(self, **kwargs) -> tuple[float, float]:
        self.calls.append(("get_exit_MolWt_gamma", kwargs))
        if kwargs["frozen"] == 1:
            return (
                self.frozen_exit_molecular_weight_g_per_mol,
                self.frozen_exit_isentropic_exponent,
            )
        return (
            self.equilibrium_exit_molecular_weight_g_per_mol,
            self.equilibrium_exit_isentropic_exponent,
        )

    def get_Throat_MolWt_gamma(self, **kwargs) -> tuple[float, float]:
        self.calls.append(("get_Throat_MolWt_gamma", kwargs))
        return self.throat_molecular_weight_g_per_mol, self.throat_isentropic_exponent

    def get_Isp(self, **kwargs) -> float:
        self.calls.append(("get_Isp", kwargs))
        if kwargs["frozen"] == 1:
            return self.frozen_specific_impulse
        return self.shifting_specific_impulse

    def get_SpeciesMassFractions(self, **kwargs) -> tuple[dict, dict]:
        self.calls.append(("get_SpeciesMassFractions", kwargs))
        if isinstance(self.species_mass_fractions, Exception):
            raise self.species_mass_fractions
        return self.species_mass_fractions


def _recording_service(
    oxidizer_to_fuel_ratio: float | None = None,
    has_condensed_phase: bool = True,
    **fake_settings,
) -> tuple[cea_service.RocketCEAService, RecordingCEA]:
    fake_cea = RecordingCEA(**fake_settings)
    service = cea_service.RocketCEAService(
        fake_cea,  # type: ignore[arg-type]
        oxidizer_to_fuel_ratio=oxidizer_to_fuel_ratio,
        has_condensed_phase=has_condensed_phase,
    )
    return service, fake_cea


def _expected_calls(**mixture_ratio: float) -> list[tuple[str, dict]]:
    combustion = {"Pc": _CHAMBER_PRESSURE_PSI, **mixture_ratio}
    expansion = {**combustion, "eps": _EXPANSION_RATIO}
    return [
        ("get_Tcomb", combustion),
        ("get_Chamber_MolWt_gamma", expansion),
        ("get_exit_MolWt_gamma", {**expansion, "frozen": 1}),
        ("get_Isp", {**expansion, "frozen": 1}),
        ("get_Isp", {**expansion, "frozen": 0}),
        ("get_SpeciesMassFractions", {**expansion, "frozen": 0}),
    ]


class TestEvaluateArguments:
    def test_without_a_mixture_ratio_no_ratio_is_passed(self):
        service, fake_cea = _recording_service()

        service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert fake_cea.calls == _expected_calls()

    def test_mixture_ratio_is_passed_to_every_call(self):
        service, fake_cea = _recording_service(oxidizer_to_fuel_ratio=2.5)

        service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO, mixture_ratio=2.3)

        assert fake_cea.calls == _expected_calls(MR=2.3)

    def test_service_mixture_ratio_is_the_default(self):
        service, fake_cea = _recording_service(oxidizer_to_fuel_ratio=2.5)

        service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert fake_cea.calls == _expected_calls(MR=2.5)

    def test_no_condensed_phase_skips_the_species_query(self):
        service, fake_cea = _recording_service(has_condensed_phase=False)

        evaluation = service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert fake_cea.calls == _expected_calls()[:-1]
        assert evaluation.fallbacks == frozenset()


class TestEvaluateResult:
    def test_values_are_converted_to_si(self):
        service, _ = _recording_service()

        evaluation = service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert evaluation == cea_service.CEAEvaluation(
            adiabatic_flame_temperature=conversions.convert_rankine_to_kelvin(
                RecordingCEA.adiabatic_flame_temperature_rankine
            ),
            chamber_molecular_weight=conversions.convert_g_per_mol_to_kg_per_mol(
                RecordingCEA.chamber_molecular_weight_g_per_mol
            ),
            chamber_isentropic_exponent=RecordingCEA.chamber_isentropic_exponent,
            exhaust_molecular_weight=conversions.convert_g_per_mol_to_kg_per_mol(
                RecordingCEA.frozen_exit_molecular_weight_g_per_mol
            ),
            exhaust_isentropic_exponent=1.25,
            frozen_specific_impulse=240.0,
            shifting_specific_impulse=RecordingCEA.shifting_specific_impulse,
            chamber_condensed_phase_content=0.0,
            exhaust_condensed_phase_content=0.0,
        )


class TestEvaluateFallbacks:
    def test_frozen_exit_exponent_at_one_falls_back_to_equilibrium(self):
        service, _ = _recording_service(frozen_exit_isentropic_exponent=1.0)

        evaluation = service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert evaluation.exhaust_isentropic_exponent == 1.22
        assert evaluation.exhaust_molecular_weight == pytest.approx(
            conversions.convert_g_per_mol_to_kg_per_mol(
                RecordingCEA.equilibrium_exit_molecular_weight_g_per_mol
            )
        )
        assert evaluation.fallbacks == {
            cea_service.CEAFallback.EXIT_ISENTROPIC_EXPONENT_FROM_EQUILIBRIUM
        }

    def test_equilibrium_exit_exponent_at_zero_falls_back_to_throat(self):
        service, fake_cea = _recording_service(
            frozen_exit_isentropic_exponent=0.0,
            equilibrium_exit_isentropic_exponent=0.0,
        )

        evaluation = service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert evaluation.exhaust_isentropic_exponent == (
            RecordingCEA.throat_isentropic_exponent
        )
        assert evaluation.exhaust_molecular_weight == pytest.approx(
            conversions.convert_g_per_mol_to_kg_per_mol(
                RecordingCEA.throat_molecular_weight_g_per_mol
            )
        )
        assert evaluation.fallbacks == {
            cea_service.CEAFallback.EXIT_ISENTROPIC_EXPONENT_FROM_THROAT
        }
        expansion = {"Pc": _CHAMBER_PRESSURE_PSI, "eps": _EXPANSION_RATIO}
        assert ("get_exit_MolWt_gamma", {**expansion, "frozen": 0}) in fake_cea.calls
        assert ("get_Throat_MolWt_gamma", expansion) in fake_cea.calls

    def test_missing_frozen_specific_impulse_falls_back_to_shifting(self):
        service, _ = _recording_service(frozen_specific_impulse=0.0)

        evaluation = service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert evaluation.frozen_specific_impulse == (
            RecordingCEA.shifting_specific_impulse
        )
        assert evaluation.fallbacks == {
            cea_service.CEAFallback.FROZEN_SPECIFIC_IMPULSE_FROM_SHIFTING
        }

    def test_missing_frozen_specific_impulse_with_a_mixture_ratio_is_kept(self):
        service, _ = _recording_service(frozen_specific_impulse=0.0)

        evaluation = service.evaluate(
            _CHAMBER_PRESSURE, _EXPANSION_RATIO, mixture_ratio=2.3
        )

        assert evaluation.frozen_specific_impulse == 0.0
        assert evaluation.fallbacks == frozenset()

    def test_failed_species_query_sets_the_condensed_phase_content_to_zero(self):
        service, _ = _recording_service(species_mass_fractions=RuntimeError("CEA"))

        evaluation = service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert evaluation.chamber_condensed_phase_content == 0.0
        assert evaluation.exhaust_condensed_phase_content == 0.0
        assert evaluation.fallbacks == {
            cea_service.CEAFallback.CONDENSED_PHASE_CONTENT_SET_TO_ZERO
        }

    def test_valid_values_record_no_fallback(self):
        service, _ = _recording_service()

        evaluation = service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert evaluation.fallbacks == frozenset()


class TestDeprecatedQueries:
    @pytest.mark.parametrize(
        "method_name, arguments, expected",
        [
            (
                "get_adiabatic_flame_temperature",
                (_CHAMBER_PRESSURE,),
                conversions.convert_rankine_to_kelvin(
                    RecordingCEA.adiabatic_flame_temperature_rankine
                ),
            ),
            (
                "get_chamber_properties",
                (_CHAMBER_PRESSURE, _EXPANSION_RATIO),
                (
                    conversions.convert_g_per_mol_to_kg_per_mol(
                        RecordingCEA.chamber_molecular_weight_g_per_mol
                    ),
                    RecordingCEA.chamber_isentropic_exponent,
                ),
            ),
            (
                "get_exhaust_properties",
                (_CHAMBER_PRESSURE, _EXPANSION_RATIO),
                (
                    conversions.convert_g_per_mol_to_kg_per_mol(
                        RecordingCEA.frozen_exit_molecular_weight_g_per_mol
                    ),
                    1.25,
                ),
            ),
            (
                "get_specific_impulse",
                (_CHAMBER_PRESSURE, _EXPANSION_RATIO),
                (240.0, RecordingCEA.shifting_specific_impulse),
            ),
            (
                "get_condensed_phase_content",
                (_CHAMBER_PRESSURE, _EXPANSION_RATIO),
                (0.0, 0.0),
            ),
        ],
    )
    def test_warns_and_returns_the_evaluated_values(
        self, method_name, arguments, expected
    ):
        service, _ = _recording_service()

        with pytest.warns(DeprecationWarning, match=f"{method_name} is deprecated"):
            assert getattr(service, method_name)(*arguments) == expected


class TestKnownValues:
    """CEA through RocketCEA, at 5 MPa and an expansion ratio of 8."""

    def test_potassium_nitrate_sucrose_80_20(self):
        service = cea_service.create_cea_service(
            propellant_name="KNOWN_VALUES_KN_SU_80_20",
            card_string=_kno3_sucrose_card(80.0),
        )

        evaluation = service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert evaluation.adiabatic_flame_temperature == pytest.approx(
            1710.36, abs=TWO_DECIMAL_REFERENCE_TOLERANCE
        )
        assert evaluation.chamber_molecular_weight == pytest.approx(
            0.04905, abs=FIVE_DECIMAL_MOLECULAR_WEIGHT_TOLERANCE
        )
        assert evaluation.frozen_specific_impulse == pytest.approx(
            139.66, abs=TWO_DECIMAL_REFERENCE_TOLERANCE
        )
        assert evaluation.shifting_specific_impulse == pytest.approx(
            140.02, abs=TWO_DECIMAL_REFERENCE_TOLERANCE
        )
        assert evaluation.fallbacks == frozenset()

    def test_lox_rp1_at_mixture_ratio_2_5(self):
        service = cea_service.create_cea_service(
            oxidizer_name="LOX", fuel_name="RP1", oxidizer_to_fuel_ratio=2.5
        )

        evaluation = service.evaluate(_CHAMBER_PRESSURE, _EXPANSION_RATIO)

        assert evaluation.adiabatic_flame_temperature == pytest.approx(
            3611.03, abs=TWO_DECIMAL_REFERENCE_TOLERANCE
        )
        assert evaluation.frozen_specific_impulse == pytest.approx(
            303.75, abs=TWO_DECIMAL_REFERENCE_TOLERANCE
        )
        assert evaluation.shifting_specific_impulse == pytest.approx(
            320.12, abs=TWO_DECIMAL_REFERENCE_TOLERANCE
        )
        assert evaluation.fallbacks == frozenset()


class TestServiceEdgeCases:
    """Test service behavior at extreme conditions."""

    def test_very_low_pressure(self):
        """Test service at very low chamber pressure."""
        service = cea_service.create_cea_service(
            oxidizer_name="LOX", fuel_name="RP1", oxidizer_to_fuel_ratio=2.5
        )

        # 0.1 MPa (1 bar)
        evaluation = service.evaluate(1e5, 8.0)
        assert evaluation.adiabatic_flame_temperature > 0

        mw = evaluation.chamber_molecular_weight
        k = evaluation.chamber_isentropic_exponent
        assert 0.01 < mw < 0.05
        assert 1.0 < k < 1.5

    def test_very_high_pressure(self):
        """Test service at very high chamber pressure."""
        service = cea_service.create_cea_service(
            oxidizer_name="LOX", fuel_name="RP1", oxidizer_to_fuel_ratio=2.5
        )

        # 20 MPa (200 bar)
        temp = service.evaluate(2e7, 8.0).adiabatic_flame_temperature
        assert temp > 0, "Should handle high pressure"

    def test_extreme_expansion_ratios(self):
        """Test service with extreme expansion ratios."""
        service = cea_service.create_cea_service(
            oxidizer_name="LOX", fuel_name="RP1", oxidizer_to_fuel_ratio=2.5
        )

        # Very low expansion ratio (subsonic)
        isp_low = service.evaluate(3e6, 2.0).frozen_specific_impulse
        assert isp_low > 0

        # Very high expansion ratio (vacuum)
        isp_high = service.evaluate(3e6, 50.0).frozen_specific_impulse
        assert isp_high > isp_low, "Higher expansion should give higher Isp"


class TestRegistryIsolation:
    """
    Repeated calls with the same user-facing propellant name but different
    cards must not clobber each other in RocketCEA's process-global registry.

    Without name-mangling the second registration silently wins and both
    services return identical properties.
    """

    def test_same_name_different_cards_keep_distinct_properties(self):
        shared_name = "REGISTRY_ISOLATION_PROBE"

        service_a = cea_service.create_cea_service(
            propellant_name=shared_name, card_string=_kno3_sucrose_card(65.0)
        )
        service_b = cea_service.create_cea_service(
            propellant_name=shared_name, card_string=_kno3_sucrose_card(80.0)
        )

        chamber_pressure = 3e6
        expansion_ratio = 8.0

        evaluation_a = service_a.evaluate(chamber_pressure, expansion_ratio)
        evaluation_b = service_b.evaluate(chamber_pressure, expansion_ratio)
        temp_a = evaluation_a.adiabatic_flame_temperature
        temp_b = evaluation_b.adiabatic_flame_temperature
        isp_a = evaluation_a.frozen_specific_impulse
        isp_b = evaluation_b.frozen_specific_impulse

        assert abs(temp_a - temp_b) > 5.0, (
            f"Adiabatic flame temperatures should differ between distinct "
            f"compositions registered under the same name; got "
            f"{temp_a:.2f} K vs {temp_b:.2f} K"
        )
        assert abs(isp_a - isp_b) > 0.5, (
            f"Specific impulses should differ between distinct compositions "
            f"registered under the same name; got {isp_a:.3f} s vs {isp_b:.3f} s"
        )

    def test_same_name_custom_oxidizer_keeps_distinct_properties(self):
        shared_ox_name = "REGISTRY_ISOLATION_OX"
        fuel_card = (
            "name CustomMMH  C 1 H 6 N 2  wt%=100.0\n"
            "h,cal=12800.0  t(k)=298.15  rho,g/cc=0.866"
        )

        ox_card_a = (
            "name CustomOxA  N 2 O 4  wt%=100.0\n"
            "h,cal=-4676.0  t(k)=298.15  rho,g/cc=1.443"
        )
        # Different heat of formation -> different combustion temperature.
        ox_card_b = (
            "name CustomOxB  N 2 O 4  wt%=100.0\n"
            "h,cal=2000.0  t(k)=298.15  rho,g/cc=1.443"
        )

        service_a = cea_service.create_cea_service(
            oxidizer_name=shared_ox_name,
            oxidizer_card_string=ox_card_a,
            fuel_name="REGISTRY_ISOLATION_FUEL_A",
            fuel_card_string=fuel_card,
            oxidizer_to_fuel_ratio=1.65,
        )
        service_b = cea_service.create_cea_service(
            oxidizer_name=shared_ox_name,
            oxidizer_card_string=ox_card_b,
            fuel_name="REGISTRY_ISOLATION_FUEL_B",
            fuel_card_string=fuel_card,
            oxidizer_to_fuel_ratio=1.65,
        )

        temp_a = service_a.evaluate(3e6, 8.0).adiabatic_flame_temperature
        temp_b = service_b.evaluate(3e6, 8.0).adiabatic_flame_temperature

        assert abs(temp_a - temp_b) > 5.0, (
            f"Adiabatic flame temperatures should differ between oxidizers with "
            f"different heats of formation registered under the same name; got "
            f"{temp_a:.2f} K vs {temp_b:.2f} K"
        )


def test_generate_card_string_utility():
    """Test the generate_card_string utility function."""
    components = [
        {
            "name": "KNO3",
            "formula": {"K": 1.0, "N": 1.0, "O": 3.0},
            "weight_percent": 65.0,
            "heat_of_formation": -118200.0,
            "temperature": 298.15,
            "density": 2.109,
        },
        {
            "name": "Sucrose",
            "formula": {"C": 12.0, "H": 22.0, "O": 11.0},
            "weight_percent": 35.0,
            "heat_of_formation": -531900.0,
            "temperature": 298.15,
            "density": 1.587,
        },
    ]

    card = cea_service.generate_card_string(components)

    # Verify card string format
    assert "name KNO3" in card
    assert "K 1.0 N 1.0 O 3.0" in card
    assert "wt%=65.0" in card
    assert "h,cal=-118200.0" in card
    assert "name Sucrose" in card
    assert "wt%=35.0" in card

    # Empty components should raise error
    with pytest.raises(ValueError, match="No components provided"):
        cea_service.generate_card_string([])


class TestCondensedPhaseShortCircuit:
    """Test skipping the condensed-phase query when there is no condensed phase."""

    def _knsu_card(self) -> str:
        return cea_service.generate_card_string(
            [
                {
                    "name": "KNO3",
                    "formula": {"K": 1.0, "N": 1.0, "O": 3.0},
                    "weight_percent": 65.0,
                    "heat_of_formation": -118200.0,
                    "temperature": 298.15,
                    "density": 2.109,
                },
                {
                    "name": "Sucrose",
                    "formula": {"C": 12.0, "H": 22.0, "O": 11.0},
                    "weight_percent": 35.0,
                    "heat_of_formation": -531900.0,
                    "temperature": 298.15,
                    "density": 1.587,
                },
            ]
        )

    def test_default_keeps_condensed_phase_query(self):
        service = cea_service.create_cea_service(propellant_name="AP")
        assert service.has_condensed_phase is True

    def test_flag_off_overrides_real_condensed_phase(self):
        # KNSU has a significant condensed phase when queried, but flagging it
        # off must skip the query and report zero for the same composition.
        card = self._knsu_card()

        queried = cea_service.create_cea_service(
            propellant_name="TEST_KNSU_QUERIED", card_string=card
        )
        skipped = cea_service.create_cea_service(
            propellant_name="TEST_KNSU_SKIPPED",
            card_string=card,
            has_condensed_phase=False,
        )

        assert queried.evaluate(3e6, 8.0).chamber_condensed_phase_content > 0.2
        assert skipped.has_condensed_phase is False
        skipped_evaluation = skipped.evaluate(3e6, 8.0)
        assert skipped_evaluation.chamber_condensed_phase_content == 0.0
        assert skipped_evaluation.exhaust_condensed_phase_content == 0.0


class TestCondensedPhaseContent:
    @staticmethod
    def _knsb_service(molar_masses_g_per_mol: dict) -> cea_service.RocketCEAService:
        # CEA, bundled knsb card at 1000 psi and expansion ratio 8
        mass_fractions = {
            "K2CO3(L)": [0.4366, 0.4366, 0.4397, 0.0],
            "K2CO3(b)": [0.0, 0.0, 0.0, 0.4442],
            "KOH": [0.0056, 0.0056, 0.0034, 0.0],
        }
        service, _ = _recording_service(
            species_mass_fractions=(molar_masses_g_per_mol, mass_fractions)
        )
        return service

    def test_condensed_species_are_counted_in_moles_per_100_grams(self):
        service = self._knsb_service(
            {"K2CO3(L)": 138.2055, "K2CO3(b)": 138.2055, "KOH": 56.10564}
        )

        evaluation = service.evaluate(conversions.convert_psi_to_pa(1000.0), 8.0)

        assert evaluation.chamber_condensed_phase_content == pytest.approx(
            0.3159, abs=FOUR_DECIMAL_REFERENCE_TOLERANCE
        )
        assert evaluation.exhaust_condensed_phase_content == pytest.approx(
            0.3214, abs=FOUR_DECIMAL_REFERENCE_TOLERANCE
        )

    def test_missing_condensed_species_molar_mass_raises(self):
        service = self._knsb_service({"K2CO3(L)": 138.2055, "KOH": 56.10564})

        with pytest.raises(KeyError, match="K2CO3"):
            service.evaluate(conversions.convert_psi_to_pa(1000.0), 8.0)


class TestMixtureRatioOverride:
    @pytest.fixture
    def lox_rp1_service(self):
        return cea_service.create_cea_service(
            oxidizer_name="LOX", fuel_name="RP1", oxidizer_to_fuel_ratio=2.5
        )

    def test_override_changes_every_quantity(self, lox_rp1_service):
        default = lox_rp1_service.evaluate(3e6, 8.0)
        overridden = lox_rp1_service.evaluate(3e6, 8.0, mixture_ratio=1.5)

        for quantity in (
            "adiabatic_flame_temperature",
            "chamber_molecular_weight",
            "exhaust_molecular_weight",
            "frozen_specific_impulse",
            "shifting_specific_impulse",
        ):
            assert getattr(default, quantity) != pytest.approx(
                getattr(overridden, quantity)
            ), quantity

    def test_override_matches_construction_default(self, lox_rp1_service):
        explicit = lox_rp1_service.evaluate(3e6, 8.0, mixture_ratio=2.5)
        default = lox_rp1_service.evaluate(3e6, 8.0)
        assert explicit == default


class TestGenerateCardStringReactantType:
    def _component(self) -> dict:
        return {
            "name": "N2O(L)",
            "formula": {"N": 2, "O": 1},
            "weight_percent": 100.0,
            "heat_of_formation": 17038.4,
            "temperature": 300.0,
            "density": 0.7247,
        }

    def test_default_keyword_is_name(self):
        card = cea_service.generate_card_string([self._component()])
        assert card.startswith("name N2O(L)")

    @pytest.mark.parametrize(
        "reactant_type, keyword",
        [
            (cea_service.ReactantType.OXIDIZER, "oxid"),
            (cea_service.ReactantType.FUEL, "fuel"),
        ],
    )
    def test_biliquid_keywords(self, reactant_type, keyword):
        card = cea_service.generate_card_string(
            [self._component()], reactant_type=reactant_type
        )
        assert card.startswith(f"{keyword} N2O(L)")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

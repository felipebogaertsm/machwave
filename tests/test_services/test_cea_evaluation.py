import pytest

import machwave.core.conversions as conversions
import machwave.services.cea as cea_service

pytestmark = pytest.mark.core

FOUR_DECIMAL_REFERENCE_TOLERANCE = 5e-5
_CHAMBER_PRESSURE = 5e6
_EXPANSION_RATIO = 8.0
_CHAMBER_PRESSURE_PSI = conversions.convert_pa_to_psi(_CHAMBER_PRESSURE)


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
            cea_service.CEAFallback.EXHAUST_ISENTROPIC_EXPONENT_FROM_EQUILIBRIUM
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
            cea_service.CEAFallback.EXHAUST_ISENTROPIC_EXPONENT_FROM_THROAT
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

        evaluation = service.evaluate(
            conversions.convert_psi_to_pa(1000.0), _EXPANSION_RATIO
        )

        assert evaluation.chamber_condensed_phase_content == pytest.approx(
            0.3159, abs=FOUR_DECIMAL_REFERENCE_TOLERANCE
        )
        assert evaluation.exhaust_condensed_phase_content == pytest.approx(
            0.3214, abs=FOUR_DECIMAL_REFERENCE_TOLERANCE
        )

    def test_missing_condensed_species_molar_mass_raises(self):
        service = self._knsb_service({"K2CO3(L)": 138.2055, "KOH": 56.10564})

        with pytest.raises(KeyError, match="K2CO3"):
            service.evaluate(conversions.convert_psi_to_pa(1000.0), _EXPANSION_RATIO)

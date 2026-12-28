import warnings

import pytest

import machwave.core.conversions as conversions
import machwave.models.propellants.formulations.hybrid as hybrid_formulations
import machwave.services.cea as cea_service
from tests.factories import OxidizerComponentFactory

_CHAMBER_PRESSURE = 2.1e6  # [Pa]
_EXPANSION_RATIO = 4.0  # [-]

# Doran et al. (2007), as listed in Table 3 of Paravan et al. (2023)
_PUBLISHED_COEFFICIENT = 0.417  # [mm/s] for a mass flux in g/(s-cm^2)
_PUBLISHED_EXPONENT = 0.347  # [-]
_PUBLISHED_MIN_MASS_FLUX = 5.0  # [g/(s-cm^2)]
_PUBLISHED_MAX_MASS_FLUX = 23.0  # [g/(s-cm^2)]


class TestNitrousOxideHydroxylTerminatedPolybutadiene:
    @pytest.mark.parametrize(
        "mass_flux_cgs", [_PUBLISHED_MIN_MASS_FLUX, 10.0, _PUBLISHED_MAX_MASS_FLUX]
    )
    def test_matches_published_regression_rate(self, mass_flux_cgs):
        regression_rate = hybrid_formulations.N2O_HTPB.get_regression_rate(
            conversions.convert_mass_flux_cgs_to_metric(mass_flux_cgs)
        )
        # the bundled coefficient is written to five digits
        assert regression_rate == pytest.approx(
            conversions.convert_millimeter_per_second_to_meter_per_second(
                _PUBLISHED_COEFFICIENT * mass_flux_cgs**_PUBLISHED_EXPONENT
            ),
            rel=5e-5,
        )

    def test_mass_flux_range_is_the_published_one(self):
        propellant = hybrid_formulations.N2O_HTPB
        assert propellant.min_fluid_mass_flux == pytest.approx(
            conversions.convert_mass_flux_cgs_to_metric(_PUBLISHED_MIN_MASS_FLUX)
        )
        assert propellant.max_fluid_mass_flux == pytest.approx(
            conversions.convert_mass_flux_cgs_to_metric(_PUBLISHED_MAX_MASS_FLUX)
        )

    def test_oxidizer_is_saturated_liquid_at_its_temperature(self):
        oxidizer = hybrid_formulations.N2O_HTPB.fluid_component
        saturated_liquid = OxidizerComponentFactory.build(
            initial_temperature=oxidizer.initial_temperature
        )
        # the bundled values are written to 0.01 kg/m^3 and 0.1 J/mol
        assert oxidizer.density == pytest.approx(saturated_liquid.density, abs=0.005)
        assert oxidizer.enthalpy == pytest.approx(saturated_liquid.enthalpy, abs=0.05)

    @pytest.mark.parametrize("mixture_ratio", [4.0, 5.0, 6.0, 7.0, 8.0])
    def test_matches_rocketcea_built_in_fuel_card(self, mixture_ratio):
        propellant = hybrid_formulations.N2O_HTPB
        built_in = cea_service.create_cea_service(
            oxidizer_name="N2O_L_bundled",
            oxidizer_card_string=cea_service.generate_card_string(
                [propellant.fluid_component.to_cea_dict(weight_percent=100.0)],
                reactant_type=cea_service.ReactantType.OXIDIZER,
            ),
            fuel_name="HTPB",
            oxidizer_to_fuel_ratio=mixture_ratio,
        )
        with warnings.catch_warnings():
            # a CEA fallback warns
            warnings.simplefilter("error")
            properties = propellant.evaluate(
                _CHAMBER_PRESSURE, _EXPANSION_RATIO, mixture_ratio
            )

        # the same reactants, so only round-off remains
        assert properties.adiabatic_flame_temperature == pytest.approx(
            built_in.evaluate(
                _CHAMBER_PRESSURE, _EXPANSION_RATIO
            ).adiabatic_flame_temperature,
            rel=1e-6,
        )

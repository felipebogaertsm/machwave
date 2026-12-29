import numpy as np
import pytest

import machwave.core.conversions as conversions

FOUR_DECIMAL_REFERENCE_TOLERANCE = 5e-5


@pytest.mark.parametrize(
    "pa, expected_psi",
    [
        (100_000, 14.503773773020924),
        (0, 0.0),
        (-50_000, -7.251886886510462),
    ],
)
def test_convert_pa_to_psi(pa, expected_psi):
    assert conversions.convert_pa_to_psi(pa) == pytest.approx(expected_psi, rel=1e-9)


@pytest.mark.parametrize(
    "pa, expected_mpa",
    [
        (1_000_000, 1.0),
        (0, 0.0),
        (-500_000, -0.5),
    ],
)
def test_convert_pa_to_mpa(pa, expected_mpa):
    assert conversions.convert_pa_to_mpa(pa) == pytest.approx(expected_mpa, rel=1e-2)


@pytest.mark.parametrize(
    "mpa, expected_pa",
    [
        (2.5, 2_500_000.0),
        (0, 0.0),
        (-1.2, -1_200_000.0),
    ],
)
def test_convert_mpa_to_pa(mpa, expected_pa):
    assert conversions.convert_mpa_to_pa(mpa) == pytest.approx(expected_pa, rel=1e-2)


@pytest.mark.parametrize(
    "kg_m2_s, expected_slug_ft2_s",
    [
        (0.001, 1.42233e-6),
        (0.0, 0.0),
        (-0.002, -2.84466e-6),
    ],
)
def test_convert_mass_flux_metric_to_imperial(kg_m2_s, expected_slug_ft2_s):
    assert conversions.convert_mass_flux_metric_to_imperial(kg_m2_s) == pytest.approx(
        expected_slug_ft2_s, rel=1e-2
    )


def test_convert_mass_flux_cgs_to_metric():
    assert conversions.convert_mass_flux_cgs_to_metric(30.2) == pytest.approx(302.0)


@pytest.mark.parametrize(
    "meters, expected_inches",
    [
        (0.0, 0.0),
        (1.0, 39.3701),
        (0.0254, 1.0),
        (-1.0, -39.3701),
    ],
)
def test_convert_meter_to_inch(meters, expected_inches):
    assert conversions.convert_meter_to_inch(meters) == pytest.approx(
        expected_inches, rel=1e-6
    )


@pytest.mark.parametrize(
    "meters, expected_micrometres",
    [
        (0.0, 0.0),
        (1e-6, 1.0),
        (1.0, 1_000_000.0),
        (-0.5, -500_000.0),
    ],
)
def test_convert_meter_to_micrometer(meters, expected_micrometres):
    assert conversions.convert_meter_to_micrometer(meters) == pytest.approx(
        expected_micrometres, rel=1e-12
    )


def test_convert_pa_to_mpa_keeps_the_array_shape():
    pressures = np.array([[1e6, 2.5e6], [0.0, -5e5]])

    np.testing.assert_allclose(
        conversions.convert_pa_to_mpa(pressures), [[1.0, 2.5], [0.0, -0.5]]
    )


@pytest.mark.parametrize(
    "meters, expected_millimeters",
    [
        (0.0, 0.0),
        (0.0254, 25.4),
        (-1.5, -1500.0),
    ],
)
def test_convert_meter_to_millimeter(meters, expected_millimeters):
    assert conversions.convert_meter_to_millimeter(meters) == pytest.approx(
        expected_millimeters, rel=1e-12
    )


@pytest.mark.parametrize(
    "millimeters_per_second, expected_meters_per_second",
    [
        (0.0, 0.0),
        (10.708, 0.010708),
        (-2.0, -0.002),
    ],
)
def test_convert_millimeter_per_second_to_meter_per_second(
    millimeters_per_second, expected_meters_per_second
):
    speed = conversions.convert_millimeter_per_second_to_meter_per_second(
        millimeters_per_second
    )

    assert speed == pytest.approx(expected_meters_per_second, rel=1e-12)


@pytest.mark.parametrize(
    "a_imperial, n, expected_a_metric",
    [
        (0.019, 0.625, 10.82),  # KN-Sorbitol 15-117 psia
        (0.0, 0.5, 0.0),
        (1.648, -0.314, 8.77),  # KN-Sorbitol 117-218 psia
    ],
)
def test_convert_burn_rate_coefficient_to_metric(a_imperial, n, expected_a_metric):
    assert conversions.convert_burn_rate_coefficient_to_metric(
        a_imperial, n
    ) == pytest.approx(expected_a_metric, rel=1e-2)


@pytest.mark.parametrize(
    "rankine, expected_kelvin",
    [
        (0.0, 0.0),
        (491.67, 273.15),  # Water freezing point
        (671.67, 373.15),  # Water boiling point
        (1000.0, 555.56),
    ],
)
def test_convert_rankine_to_kelvin(rankine, expected_kelvin):
    assert conversions.convert_rankine_to_kelvin(rankine) == pytest.approx(
        expected_kelvin, rel=1e-2
    )


@pytest.mark.parametrize(
    "lbft3, expected_kgm3",
    [
        (0.0, 0.0),
        (62.428, 1000.0),  # Water density
        (1.0, 16.01846337),
        (100.0, 1601.846337),
    ],
)
def test_convert_lbft3_to_kgm3(lbft3, expected_kgm3):
    assert conversions.convert_lbft3_to_kgm3(lbft3) == pytest.approx(
        expected_kgm3, rel=1e-2
    )


@pytest.mark.parametrize(
    "j_per_mol, expected_cal_per_mol",
    [
        (0.0, 0.0),
        (4.184, 1.0),
        (41840.0, 10000.0),
        (-8368.0, -2000.0),
    ],
)
def test_convert_joules_per_mol_to_cal_per_mol(j_per_mol, expected_cal_per_mol):
    assert conversions.convert_joules_per_mol_to_cal_per_mol(
        j_per_mol
    ) == pytest.approx(expected_cal_per_mol, rel=1e-2)


@pytest.mark.parametrize(
    "cal_per_mol, expected_j_per_mol",
    [
        (0.0, 0.0),
        (1.0, 4.184),
        (-2000.0, -8368.0),
    ],
)
def test_convert_cal_per_mol_to_joules_per_mol(cal_per_mol, expected_j_per_mol):
    # the thermochemical calorie is exactly 4.184 J, so only round-off remains
    assert conversions.convert_cal_per_mol_to_joules_per_mol(
        cal_per_mol
    ) == pytest.approx(expected_j_per_mol, rel=1e-12)


@pytest.mark.parametrize(
    "kgm3, expected_gcc",
    [
        (0.0, 0.0),
        (1000.0, 1.0),  # Water density
        (2700.0, 2.7),  # Aluminum density
        (7850.0, 7.85),  # Steel density
    ],
)
def test_convert_kgm3_to_gcc(kgm3, expected_gcc):
    assert conversions.convert_kgm3_to_gcc(kgm3) == pytest.approx(
        expected_gcc, rel=1e-2
    )


@pytest.mark.parametrize(
    "mass_fraction, molar_mass_g_per_mol, expected_mol_per_100_g",
    [
        (0.0, 138.2055, 0.0),
        (0.4366, 138.2055, 0.3159),  # CEA, K2CO3 in bundled KNSB at 1000 psi
        (0.5, 50.0, 1.0),
    ],
)
def test_convert_mass_fraction_to_mol_per_100_g(
    mass_fraction, molar_mass_g_per_mol, expected_mol_per_100_g
):
    assert conversions.convert_mass_fraction_to_mol_per_100_g(
        mass_fraction, molar_mass_g_per_mol
    ) == pytest.approx(expected_mol_per_100_g, abs=FOUR_DECIMAL_REFERENCE_TOLERANCE)


@pytest.mark.parametrize(
    "molar_mass_g_per_mol, expected_kg_per_mol",
    [
        (0.0, 0.0),
        (18.015, 0.018015),  # water
        (28.0134, 0.0280134),  # nitrogen
    ],
)
def test_convert_g_per_mol_to_kg_per_mol(molar_mass_g_per_mol, expected_kg_per_mol):
    # the factor is exact, so only round-off remains
    assert conversions.convert_g_per_mol_to_kg_per_mol(
        molar_mass_g_per_mol
    ) == pytest.approx(expected_kg_per_mol, rel=1e-12)


@pytest.mark.parametrize(
    ("angle_degrees", "expected_radians"),
    [(180.0, np.pi), (90.0, np.pi / 2), (0.0, 0.0), (-45.0, -np.pi / 4)],
)
def test_convert_degrees_to_radians(angle_degrees, expected_radians):
    assert conversions.convert_degrees_to_radians(angle_degrees) == pytest.approx(
        expected_radians, rel=1e-12
    )


def test_convert_mass_flux_imperial_to_metric():
    # 0.45359237 kg / (0.0254 m)^2, and the conversion factor has six digits
    assert conversions.convert_mass_flux_imperial_to_metric(1.0) == pytest.approx(
        703.07, rel=1e-5
    )

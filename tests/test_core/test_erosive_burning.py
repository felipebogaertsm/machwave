import numpy as np
import pytest

import machwave.core.conversions as conversions
import machwave.core.erosive_burning as erosive_burning

# round-off of the conversions to metric and back
ROUND_OFF_TOLERANCE = 1e-12


def get_limits_imperial(chamber_pressures_psi: list[float]) -> list[float]:
    limits = erosive_burning.get_non_erosive_mass_flux_limit(
        np.array(
            [
                conversions.convert_psi_to_pa(pressure)
                for pressure in chamber_pressures_psi
            ]
        )
    )
    return [conversions.convert_mass_flux_metric_to_imperial(limit) for limit in limits]


def test_mass_flux_limit_matches_rogers():
    assert get_limits_imperial([400, 600, 800, 1400]) == pytest.approx(
        [1.0, 1.0, 1.75, 2.0], rel=ROUND_OFF_TOLERANCE
    )


def test_mass_flux_limit_is_constant_outside_the_published_pressures():
    assert get_limits_imperial([15, 3000]) == pytest.approx(
        [1.0, 2.0], rel=ROUND_OFF_TOLERANCE
    )


def test_mass_flux_limit_is_interpolated_between_published_pressures():
    assert get_limits_imperial([700, 1100]) == pytest.approx(
        [1.375, 1.875], rel=ROUND_OFF_TOLERANCE
    )

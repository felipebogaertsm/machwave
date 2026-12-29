import re
import warnings

import pytest

import machwave.models.grain as grain_models
import machwave.simulation as machwave_simulation
from tests.factories import (
    BatesSegmentFactory,
    CombustionChamberFactory,
    ConicalGrainSegmentFactory,
    NozzleFactory,
    SolidMotorFactory,
    SolidMotorThrustChamberFactory,
)

THROAT_DIAMETER = 0.022
OUTER_DIAMETER = 0.085
SEGMENT_LENGTH = 0.150

# the message rounds both values to 1 kg/(s-m^2)
MESSAGE_ROUNDING = 0.5


def build_bates_segment(core_diameter: float) -> grain_models.GrainSegment:
    return BatesSegmentFactory.build(
        outer_diameter=OUTER_DIAMETER,
        core_diameter=core_diameter,
        length=SEGMENT_LENGTH,
    )


def build_conical_segment(
    *, forward_core_diameter: float, aft_core_diameter: float
) -> grain_models.GrainSegment:
    return ConicalGrainSegmentFactory.build(
        outer_diameter=OUTER_DIAMETER,
        upper_core_diameter=forward_core_diameter,
        lower_core_diameter=aft_core_diameter,
        length=SEGMENT_LENGTH,
    )


def run_motor(
    *segments: grain_models.GrainSegment, throat_diameter: float = THROAT_DIAMETER
) -> tuple[machwave_simulation.SimulationResult, list[str]]:
    """Run a motor and return its result and erosive burning warnings."""
    grain = grain_models.Grain(segments=list(segments), spacing=0.01)
    motor = SolidMotorFactory.build(
        grain=grain,
        thrust_chamber=SolidMotorThrustChamberFactory.build(
            nozzle=NozzleFactory.build(throat_diameter=throat_diameter),
            combustion_chamber=CombustionChamberFactory.build(
                inner_diameter=0.090, internal_length=grain.total_length + 0.01
            ),
        ),
    )
    params = machwave_simulation.InternalBallisticsSimulationParams(
        d_t=0.01, igniter_pressure=1e6, external_pressure=1e5
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = machwave_simulation.InternalBallisticsSimulation(
            motor=motor, params=params
        ).run()
    return result, [
        str(warning.message)
        for warning in caught
        if "erosive burning" in str(warning.message)
    ]


def test_motor_within_both_limits_gives_no_warning():
    result, messages = run_motor(build_bates_segment(0.045), throat_diameter=0.012)

    # well above the igniter pressure, so the grain drives the flow
    assert result.chamber_pressure.max() > 2e6
    assert messages == []


def test_mass_flux_above_the_limit_names_the_segment_flux_and_limit():
    result, messages = run_motor(
        *[build_bates_segment(0.045)] * 5, throat_diameter=0.030
    )

    assert len(messages) == 1
    match = re.search(
        r"segment (\d+) .*?([\d.]+) kg/\(s-m\^2\).*?([\d.]+) kg/\(s-m\^2\)", messages[0]
    )
    assert match is not None
    segment, mass_flux, limit = match.groups()
    # the aft segment carries the flow of the other four
    assert int(segment) == 5
    # a constant port along the segment has its aft flux everywhere
    assert float(mass_flux) == pytest.approx(
        result.grain_mass_flux[4].max(), abs=MESSAGE_ROUNDING
    )
    # below 4.1 MPa the published limit is 703 kg/(s-m^2)
    assert result.chamber_pressure.max() < 4.1e6
    assert float(limit) == pytest.approx(703, abs=MESSAGE_ROUNDING)


def test_port_to_throat_area_ratio_below_the_limit_gives_the_ratio_and_limit():
    _, messages = run_motor(build_bates_segment(THROAT_DIAMETER * 1.25**0.5))

    ratio_messages = [message for message in messages if "area ratio" in message]
    assert len(ratio_messages) == 1
    assert "1.25" in ratio_messages[0]
    assert "1.36" in ratio_messages[0]


def test_port_to_throat_area_ratio_above_the_limit_gives_no_ratio_warning():
    _, messages = run_motor(build_bates_segment(THROAT_DIAMETER * 1.40**0.5))

    assert not [message for message in messages if "area ratio" in message]


def test_port_widening_towards_the_nozzle_is_judged_at_its_aft_end():
    # the forward end alone would be below the area ratio limit
    _, messages = run_motor(
        build_conical_segment(
            forward_core_diameter=THROAT_DIAMETER, aft_core_diameter=0.055
        )
    )

    assert messages == []


def test_port_narrowing_towards_the_nozzle_is_judged_at_its_aft_end():
    _, messages = run_motor(
        build_conical_segment(
            forward_core_diameter=0.055, aft_core_diameter=THROAT_DIAMETER
        )
    )

    assert [message for message in messages if "area ratio" in message]

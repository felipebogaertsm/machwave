"""Tests for the segments a Grain is built from."""

import pytest

import machwave.models.grain as grain_models
import machwave.montecarlo as montecarlo
import machwave.simulation as machwave_simulation
from tests.factories import BatesSegmentFactory


def test_grain_without_segments_is_rejected():
    with pytest.raises(ValueError, match="at least one segment, got 0"):
        grain_models.Grain(segments=[])


def test_item_that_is_not_a_segment_is_rejected():
    segments = [BatesSegmentFactory.build(), "segment"]

    with pytest.raises(
        TypeError, match=r"segments\[1\] must be a GrainSegment, got str"
    ):
        grain_models.Grain(segments=segments)  # type: ignore[arg-type]


def test_grain_does_not_follow_later_changes_to_the_list():
    segments = [BatesSegmentFactory.build()]
    grain = grain_models.Grain(segments=segments)

    segments.append(BatesSegmentFactory.build())

    assert grain.segment_count == 1


def test_monte_carlo_samples_segments_given_as_a_tuple():
    segment = BatesSegmentFactory.build(
        length=montecarlo.MonteCarloParameter(0.2, spread=0.005)
    )
    driver = montecarlo.MonteCarloSimulation(
        parameters=[grain_models.Grain(segments=(segment,))],
        number_of_scenarios=1,
        simulation=machwave_simulation.InternalBallisticsSimulation,
    )

    (grain,) = driver.generate_scenario()

    assert not isinstance(grain.segments[0].length, montecarlo.MonteCarloParameter)

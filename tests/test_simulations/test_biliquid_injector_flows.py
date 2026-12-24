"""The injector flow the biliquid step takes from the feed system."""

from __future__ import annotations

import pytest

import machwave.models.feed_systems as feed_systems_models
import machwave.simulation.feed_system_state as feed_system_states
from tests.factories import (
    FluidStateFactory,
    InjectorElementFactory,
    InjectorFactory,
    PropellantLineFactory,
    SingleLinePressureFedFeedSystemFactory,
)

CHAMBER_PRESSURE = 30e5
TIME_STEP = 1e-4


def get_fuel_flow(*, fuel_mass, is_feeding):
    line = PropellantLineFactory.build(
        name="fuel",
        resistance=feed_systems_models.QuadraticLoss(
            loss_coefficient=5.0, flow_area=3.0e-5
        ),
    )
    return feed_system_states.get_injector_mass_flows(
        CHAMBER_PRESSURE,
        feed_system=SingleLinePressureFedFeedSystemFactory.build(line=line),
        injector=InjectorFactory.build(
            elements={"fuel": InjectorElementFactory.build()}
        ),
        head_states={
            "fuel": FluidStateFactory.build(
                fluid_name="Ethanol", pressure=55e5, density=790.0
            )
        },
        line_masses={"fuel": fuel_mass},
        is_feeding=is_feeding,
        time_step=TIME_STEP,
    )["fuel"]


def test_no_line_delivers_more_than_it_holds_over_the_step():
    assert get_fuel_flow(fuel_mass=1e-6, is_feeding=True) == pytest.approx(
        1e-6 / TIME_STEP
    )


def test_no_line_flows_once_the_feed_system_stops():
    assert get_fuel_flow(fuel_mass=1.0, is_feeding=False) == 0.0

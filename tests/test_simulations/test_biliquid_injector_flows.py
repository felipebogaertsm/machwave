"""The injector flow the biliquid step takes from the feed system."""

from __future__ import annotations

import pytest

import machwave.models.feed_systems as feed_systems_models
import machwave.models.thrust_chamber.injector as injector_models
import machwave.simulation.biliquid.states as biliquid_states
from tests.factories import (
    FluidStateFactory,
    InjectorElementFactory,
    PropellantLineFactory,
)

HEAD_PRESSURE = 55e5
CHAMBER_PRESSURE = 30e5
DENSITY = 790.0


class TestRemainingMassCap:
    def test_no_line_delivers_more_than_it_holds_over_the_step(self):
        element = InjectorElementFactory.build()
        line = PropellantLineFactory.build(
            name="fuel",
            resistance=feed_systems_models.QuadraticLoss(
                loss_coefficient=5.0, flow_area=3.0e-5
            ),
        )
        injector = injector_models.Injector(elements={"fuel": element})

        flows = biliquid_states.get_injector_mass_flows(
            CHAMBER_PRESSURE,
            feed_system=feed_systems_models.SingleLinePressureFedFeedSystem(line),
            injector=injector,
            head_states={
                "fuel": FluidStateFactory.build(
                    fluid_name="Ethanol", pressure=HEAD_PRESSURE, density=DENSITY
                )
            },
            line_masses={"fuel": 1e-6},
            is_feeding=True,
            time_step=1e-4,
        )

        assert flows["fuel"] == pytest.approx(1e-2)


def test_no_line_flows_once_the_feed_system_stops():
    line = PropellantLineFactory.build(name="fuel")

    flows = biliquid_states.get_injector_mass_flows(
        CHAMBER_PRESSURE,
        feed_system=feed_systems_models.SingleLinePressureFedFeedSystem(line),
        injector=injector_models.Injector(
            elements={"fuel": InjectorElementFactory.build()}
        ),
        head_states={
            "fuel": FluidStateFactory.build(
                fluid_name="Ethanol", pressure=HEAD_PRESSURE, density=DENSITY
            )
        },
        line_masses={"fuel": 1.0},
        is_feeding=False,
        time_step=1e-4,
    )

    assert flows == {"fuel": 0.0}

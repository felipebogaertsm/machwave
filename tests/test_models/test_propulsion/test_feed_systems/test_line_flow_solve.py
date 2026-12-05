"""The injector flow of a line solved together with its own loss."""

from __future__ import annotations

import math

import pytest

import machwave.models.feed_systems as feed_systems_models
import machwave.models.feed_systems.base as feed_system_base
import machwave.models.thrust_chamber.injector as injector_models
from tests.factories import (
    FluidStateFactory,
    InjectorElementFactory,
    InjectorFactory,
    PropellantLineFactory,
    SingleLinePressureFedFeedSystemFactory,
    TankFactory,
)

HEAD_PRESSURE = 55e5
CHAMBER_PRESSURE = 30e5
DENSITY = 790.0
ETHANOL_HEAD = FluidStateFactory.build(
    fluid_name="Ethanol", pressure=HEAD_PRESSURE, density=DENSITY
)


def solve(line, element, head_state=None, chamber_pressure=CHAMBER_PRESSURE):
    feed_system = SingleLinePressureFedFeedSystemFactory.build(line=line)
    return feed_system.get_line_mass_flows(
        chamber_pressure,
        injector=InjectorFactory.build(elements={line.name: element}),
        head_states={line.name: head_state or ETHANOL_HEAD},
    )[line.name]


def get_solve_tolerance(element, head_state, chamber_pressure=CHAMBER_PRESSURE):
    return feed_system_base._LINE_FLOW_RELATIVE_TOLERANCE * element.get_mass_flow(
        inlet=head_state, chamber_pressure=chamber_pressure
    )


class TestIncompressibleSeriesResistances:
    """Two quadratic resistances in series add (Idelchik 1996, Chapter 1)."""

    @pytest.mark.parametrize("loss_coefficient", [0.5, 5.0, 50.0])
    def test_matches_the_closed_form(self, loss_coefficient):
        element = InjectorElementFactory.build(discharge_coefficient=0.6, area=1.5e-5)
        resistance = feed_systems_models.QuadraticLoss(
            loss_coefficient=loss_coefficient, flow_area=3.0e-5
        )
        line = PropellantLineFactory.build(resistance=resistance)

        expected = math.sqrt(
            2.0
            * DENSITY
            * (HEAD_PRESSURE - CHAMBER_PRESSURE)
            / (1.0 / (0.6 * 1.5e-5) ** 2 + loss_coefficient / 3.0e-5**2)
        )

        assert solve(line, element) == pytest.approx(
            expected, abs=get_solve_tolerance(element, ETHANOL_HEAD)
        )

    def test_a_line_without_resistance_is_the_bare_orifice(self):
        element = InjectorElementFactory.build(discharge_coefficient=0.6, area=1.5e-5)
        line = PropellantLineFactory.build()

        assert solve(line, element) == pytest.approx(
            0.6 * 1.5e-5 * math.sqrt(2.0 * DENSITY * (HEAD_PRESSURE - CHAMBER_PRESSURE))
        )


class TestNoFlow:
    def test_no_flow_once_the_chamber_reaches_the_head(self):
        element = InjectorElementFactory.build()
        line = PropellantLineFactory.build(
            resistance=feed_systems_models.QuadraticLoss(
                loss_coefficient=5.0, flow_area=3.0e-5
            )
        )

        assert solve(line, element, chamber_pressure=HEAD_PRESSURE) == 0.0

    def test_flows_on_a_drop_below_the_design_line_loss(self):
        """A fixed 2 bar loss would have stopped this 0.1 bar drop from flowing."""
        element = InjectorElementFactory.build()
        line = PropellantLineFactory.build(
            resistance=feed_systems_models.QuadraticLoss.from_design_point(
                pressure_drop=2e5, mass_flow=0.5, density=DENSITY, flow_area=9.37e-5
            )
        )

        assert solve(line, element, chamber_pressure=HEAD_PRESSURE - 1e4) > 0.0


class TestFixedPressureDrop:
    def test_the_element_sees_the_head_less_the_drop(self):
        element = InjectorElementFactory.build(discharge_coefficient=0.6, area=1.5e-5)
        line = PropellantLineFactory.build(
            resistance=feed_systems_models.FixedPressureDrop(pressure_drop=2e5)
        )
        expected = (
            0.6
            * 1.5e-5
            * math.sqrt(2.0 * DENSITY * (HEAD_PRESSURE - 2e5 - CHAMBER_PRESSURE))
        )

        assert solve(line, element) == pytest.approx(
            expected, abs=get_solve_tolerance(element, ETHANOL_HEAD)
        )

    def test_no_flow_on_a_drop_below_the_line_loss(self):
        element = InjectorElementFactory.build()
        line = PropellantLineFactory.build(
            resistance=feed_systems_models.FixedPressureDrop(pressure_drop=2e5)
        )

        assert solve(line, element, chamber_pressure=HEAD_PRESSURE - 1e4) == 0.0


class TestHomogeneousEquilibrium:
    def test_the_element_sees_the_head_less_the_line_drop(self):
        element = InjectorElementFactory.build(
            area=1.4e-5 / 0.48, mass_flow_model=injector_models.MassFlowModel.HEM
        )
        line = PropellantLineFactory.build(
            resistance=feed_systems_models.QuadraticLoss(
                loss_coefficient=5.0, flow_area=2.0e-5
            )
        )
        head = FluidStateFactory.build(
            fluid_name="N2O", pressure=57e5, temperature=300.0, density=725.0
        )

        flow = solve(line, element, head_state=head)
        injector_inlet = FluidStateFactory.build(
            fluid_name="N2O",
            pressure=57e5 - line.resistance.get_pressure_drop(flow, 725.0),
            temperature=300.0,
            density=725.0,
        )

        lossless_flow = element.get_mass_flow(
            inlet=head, chamber_pressure=CHAMBER_PRESSURE
        )

        assert 0.0 < flow < lossless_flow
        # the element flow can miss by up to twice the solve tolerance
        assert flow == pytest.approx(
            element.get_mass_flow(
                inlet=injector_inlet, chamber_pressure=CHAMBER_PRESSURE
            ),
            abs=2.0 * feed_system_base._LINE_FLOW_RELATIVE_TOLERANCE * lossless_flow,
        )

    def test_a_saturated_inlet_passes_the_lossless_flow(self):
        """The homogeneous equilibrium flux does not fall with inlet pressure here."""
        element = InjectorElementFactory.build(
            area=1.4e-5 / 0.48, mass_flow_model=injector_models.MassFlowModel.HEM
        )
        line = PropellantLineFactory.build(
            resistance=feed_systems_models.QuadraticLoss(
                loss_coefficient=5.0, flow_area=2.0e-5
            )
        )
        tank = TankFactory.build(fluid_name="N2O", temperature=300.0)
        head = FluidStateFactory.build(
            fluid_name="N2O",
            pressure=tank.get_pressure(
                tank.initial_fluid_mass, tank.initial_internal_energy
            ),
            temperature=300.0,
            density=tank.get_density(
                tank.initial_fluid_mass, tank.initial_internal_energy
            ),
        )

        assert solve(line, element, head_state=head) == pytest.approx(
            element.get_mass_flow(inlet=head, chamber_pressure=CHAMBER_PRESSURE)
        )


def test_rejects_an_element_with_no_line_in_the_system():
    feed_system = SingleLinePressureFedFeedSystemFactory.build(
        line=PropellantLineFactory.build(name="oxidizer")
    )

    with pytest.raises(ValueError, match="no line"):
        feed_system.get_line_mass_flows(
            CHAMBER_PRESSURE,
            injector=InjectorFactory.build(
                elements={"fuel": InjectorElementFactory.build()}
            ),
            head_states={"fuel": ETHANOL_HEAD},
        )


@pytest.mark.parametrize(
    "resistance, expected",
    [
        (feed_systems_models.FixedPressureDrop(pressure_drop=2e5), HEAD_PRESSURE - 2e5),
        (
            feed_systems_models.QuadraticLoss(loss_coefficient=5.0, flow_area=3.0e-5),
            HEAD_PRESSURE,
        ),
    ],
)
def test_the_zero_flow_inlet_pressure_is_the_head_less_the_loss_at_no_flow(
    resistance, expected
):
    feed_system = SingleLinePressureFedFeedSystemFactory.build(
        line=PropellantLineFactory.build(name="fuel", resistance=resistance)
    )

    assert feed_system.get_zero_flow_inlet_pressures({"fuel": ETHANOL_HEAD}) == {
        "fuel": pytest.approx(expected)
    }


@pytest.mark.parametrize(
    "head_states",
    [{"fuel": ETHANOL_HEAD}, {}, {"oxidizer": ETHANOL_HEAD, "fuel": ETHANOL_HEAD}],
)
def test_the_zero_flow_inlet_pressure_needs_a_head_state_for_every_line(head_states):
    feed_system = SingleLinePressureFedFeedSystemFactory.build(
        line=PropellantLineFactory.build(name="oxidizer")
    )

    with pytest.raises(ValueError, match="head states must name the lines"):
        feed_system.get_zero_flow_inlet_pressures(head_states)


def test_rejects_an_element_with_no_head_state():
    feed_system = SingleLinePressureFedFeedSystemFactory.build(
        line=PropellantLineFactory.build(name="fuel")
    )

    with pytest.raises(ValueError, match="no head state"):
        feed_system.get_line_mass_flows(
            CHAMBER_PRESSURE,
            injector=InjectorFactory.build(
                elements={"fuel": InjectorElementFactory.build()}
            ),
            head_states={},
        )

import numpy as np
import pytest

import machwave.models.feed_systems as feed_systems_models
import machwave.models.propellants as propellants_models
from machwave.models.feed_systems.lines import LineState
from tests.factories import (
    InjectorElementFactory,
    InjectorFactory,
    PropellantLineFactory,
    SingleLinePressureFedFeedSystemFactory,
    TankFactory,
    TankPlacementFactory,
)

RESISTANCE = feed_systems_models.QuadraticLoss(loss_coefficient=5.0, flow_area=2.0e-5)


def line_states(feed_system):
    return {name: line.initial_state for name, line in feed_system.lines.items()}


class TestHeadState:
    def test_the_head_reads_the_tank(self):
        tank = TankFactory.build(fluid_name="N2O", initial_fluid_mass=5.0)
        feed_system = SingleLinePressureFedFeedSystemFactory.build(
            line=PropellantLineFactory.build(tank=tank)
        )

        head = feed_system.get_head_states(
            feed_system.get_tank_states(line_states(feed_system))
        )["oxidizer"]

        internal_energy = tank.initial_internal_energy
        assert head.fluid_name == "N2O"
        assert head.pressure == pytest.approx(
            tank.get_state(
                LineState(fluid_mass=5.0, internal_energy=internal_energy)
            ).pressure
        )
        assert head.temperature == pytest.approx(
            tank.get_state(
                LineState(fluid_mass=5.0, internal_energy=internal_energy)
            ).temperature
        )
        assert head.density == pytest.approx(
            tank.get_state(
                LineState(fluid_mass=5.0, internal_energy=internal_energy)
            ).density
        )

    def test_the_line_head_is_the_tank_pressure_whatever_the_resistance(self):
        """The line loss depends on the flow, so the cycle leaves it out."""
        feed_system = SingleLinePressureFedFeedSystemFactory.build(
            line=PropellantLineFactory.build(resistance=RESISTANCE)
        )
        tank = feed_system.line.tank

        pressures = feed_system.get_head_pressures(
            feed_system.get_tank_states(line_states(feed_system))
        )

        assert pressures["oxidizer"] == pytest.approx(
            tank.get_state(
                LineState(
                    fluid_mass=tank.initial_fluid_mass,
                    internal_energy=tank.initial_internal_energy,
                )
            ).pressure
        )

    def test_an_empty_tank_delivers_no_pressure(self):
        feed_system = SingleLinePressureFedFeedSystemFactory.build()

        pressures = feed_system.get_head_pressures(
            feed_system.get_tank_states({"oxidizer": LineState(fluid_mass=0.0)})
        )

        assert pressures["oxidizer"] == 0.0

    def test_an_isothermal_tank_blows_down_as_it_drains(self):
        feed_system = SingleLinePressureFedFeedSystemFactory.build(
            line=PropellantLineFactory.build(
                tank=TankFactory.build(
                    fluid_name="N2O", initial_fluid_mass=5.0, isothermal=True
                )
            )
        )

        pressures = [
            feed_system.get_head_pressures(
                feed_system.get_tank_states({"oxidizer": LineState(fluid_mass=mass)})
            )["oxidizer"]
            for mass in (5.0, 0.5, 0.05)
        ]

        assert pressures[0] >= pressures[1] > pressures[2]


class TestSingleLineContract:
    def test_the_system_feeds_exactly_one_line(self):
        feed_system = SingleLinePressureFedFeedSystemFactory.build()

        assert list(feed_system.lines) == ["oxidizer"]
        assert feed_system.line is feed_system.lines["oxidizer"]

    def test_the_initial_propellant_mass_is_the_one_tank_loading(self):
        feed_system = SingleLinePressureFedFeedSystemFactory.build()

        assert feed_system.get_initial_propellant_mass() == pytest.approx(
            feed_system.line.tank.initial_fluid_mass
        )

    def test_a_monoliquid_line_carries_the_fuel_role(self):
        feed_system = SingleLinePressureFedFeedSystemFactory.build(
            line=PropellantLineFactory.build(name="propellant", role="fuel")
        )

        assert feed_system.get_lines_with_role(
            propellants_models.ComponentRole.FUEL
        ) == (feed_system.line,)
        assert (
            feed_system.get_lines_with_role(propellants_models.ComponentRole.OXIDIZER)
            == ()
        )

    def test_one_line_feeds_one_injector_element(self):
        """The line flow solve holds below two lines."""
        feed_system = SingleLinePressureFedFeedSystemFactory.build()
        injector = InjectorFactory.build(
            elements={"oxidizer": InjectorElementFactory.build()}
        )

        flows = feed_system.get_line_mass_flows(
            20e5,
            injector=injector,
            head_states=feed_system.get_head_states(
                feed_system.get_tank_states(line_states(feed_system))
            ),
        )

        assert list(flows) == ["oxidizer"]
        assert flows["oxidizer"] > 0.0

    def test_the_line_holds_the_flow_below_the_lossless_one(self):
        lossless = SingleLinePressureFedFeedSystemFactory.build()
        with_line = SingleLinePressureFedFeedSystemFactory.build(
            line=PropellantLineFactory.build(resistance=RESISTANCE)
        )
        injector = InjectorFactory.build(
            elements={"oxidizer": InjectorElementFactory.build()}
        )

        flows = [
            feed_system.get_line_mass_flows(
                20e5,
                injector=injector,
                head_states=feed_system.get_head_states(
                    feed_system.get_tank_states(line_states(feed_system))
                ),
            )["oxidizer"]
            for feed_system in (with_line, lossless)
        ]

        assert 0.0 < flows[0] < flows[1]


class TestOxidizerTankConstructor:
    def test_names_the_line_oxidizer(self):
        feed_system = (
            feed_systems_models.SingleLinePressureFedFeedSystem.from_oxidizer_tank(
                oxidizer_tank=TankFactory.build()
            )
        )

        assert feed_system.line.name == "oxidizer"
        assert feed_system.line.role is propellants_models.ComponentRole.OXIDIZER

    def test_carries_the_line_resistance(self):
        feed_system = (
            feed_systems_models.SingleLinePressureFedFeedSystem.from_oxidizer_tank(
                oxidizer_tank=TankFactory.build(), line_resistance=RESISTANCE
            )
        )

        assert feed_system.line.resistance is RESISTANCE

    def test_a_line_without_resistance_is_lossless(self):
        feed_system = (
            feed_systems_models.SingleLinePressureFedFeedSystem.from_oxidizer_tank(
                oxidizer_tank=TankFactory.build()
            )
        )

        assert feed_system.line.resistance is feed_systems_models.lines.LOSSLESS_LINE


class TestPropellantMassProperties:
    def test_a_liquid_full_tank_is_a_uniform_cylinder_from_its_aft_end(self):
        liquid_density = TankFactory.build(
            fluid_name="N2O", isothermal=True
        ).saturated_liquid_density
        tank = TankFactory.build(
            fluid_name="N2O",
            volume=0.01,
            initial_fluid_mass=liquid_density * 0.01,
            isothermal=True,
        )
        feed_system = SingleLinePressureFedFeedSystemFactory.build(
            line=PropellantLineFactory.build(
                tank=tank,
                tank_placement=TankPlacementFactory.build(
                    inner_diameter=0.2, nozzle_exit_to_aft_end_distance=0.5
                ),
            )
        )
        mass = tank.initial_fluid_mass
        radius = 0.1
        length = 0.01 / (np.pi * radius**2)

        center_of_gravity, moment_of_inertia = (
            feed_system.get_propellant_mass_properties(
                feed_system.get_tank_states(line_states(feed_system))
            )
        )

        transverse = mass * (radius**2 / 4 + length**2 / 12)
        np.testing.assert_allclose(center_of_gravity, [0.5 + length / 2, 0.0, 0.0])
        np.testing.assert_allclose(
            moment_of_inertia, np.diag([mass * radius**2 / 2, transverse, transverse])
        )

    def test_an_unplaced_tank_gives_no_center_of_gravity_and_zero_inertia(self):
        feed_system = SingleLinePressureFedFeedSystemFactory.build()

        center_of_gravity, moment_of_inertia = (
            feed_system.get_propellant_mass_properties(
                feed_system.get_tank_states(line_states(feed_system))
            )
        )

        assert np.isnan(center_of_gravity).all()
        np.testing.assert_array_equal(moment_of_inertia, np.zeros((3, 3)))

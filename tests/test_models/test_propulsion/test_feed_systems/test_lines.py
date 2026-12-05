import dataclasses

import pytest

import machwave.models.feed_systems.lines as line_models
import machwave.models.propellants as propellants_models
from tests.factories import PropellantLineFactory, TankFactory


class TestPropellantLine:
    def test_carries_a_name_a_role_and_a_tank(self):
        tank = TankFactory.build()
        line = PropellantLineFactory.build(name="oxidizer", tank=tank)

        assert line.name == "oxidizer"
        assert line.role is propellants_models.ComponentRole.OXIDIZER
        assert line.tank is tank

    def test_coerces_the_role_from_its_value(self):
        line = PropellantLineFactory.build(role="fuel")

        assert line.role is propellants_models.ComponentRole.FUEL

    def test_an_additive_line_is_a_valid_role(self):
        line = PropellantLineFactory.build(name="diluent", role="additive")

        assert line.role is propellants_models.ComponentRole.ADDITIVE

    def test_rejects_an_empty_name(self):
        with pytest.raises(ValueError, match="name"):
            PropellantLineFactory.build(name="")

    def test_rejects_an_unknown_role(self):
        with pytest.raises(ValueError, match="pressurant"):
            PropellantLineFactory.build(role="pressurant")

    def test_is_frozen(self):
        line = PropellantLineFactory.build()

        with pytest.raises(dataclasses.FrozenInstanceError):
            line.name = "fuel"


class TestPropellantLineInitialState:
    def test_starts_at_the_tank_loading(self):
        tank = TankFactory.build(initial_fluid_mass=4.0)
        line = PropellantLineFactory.build(tank=tank)

        assert line.initial_state.fluid_mass == pytest.approx(4.0)

    def test_an_isothermal_tank_carries_no_internal_energy(self):
        line = PropellantLineFactory.build(tank=TankFactory.build(isothermal=True))

        assert line.initial_state.internal_energy is None

    def test_a_tank_running_an_energy_balance_starts_at_its_loaded_energy(self):
        tank = TankFactory.build(isothermal=False)
        line = PropellantLineFactory.build(tank=tank)

        assert line.initial_state.internal_energy == pytest.approx(
            tank.initial_internal_energy
        )


class TestLineState:
    def test_defaults_to_no_internal_energy(self):
        state = line_models.LineState(fluid_mass=1.0)

        assert state.fluid_mass == pytest.approx(1.0)
        assert state.internal_energy is None

    def test_an_empty_line_is_a_valid_state(self):
        assert line_models.LineState(fluid_mass=0.0).fluid_mass == 0.0

    def test_rejects_a_negative_fluid_mass(self):
        with pytest.raises(ValueError, match="fluid_mass"):
            line_models.LineState(fluid_mass=-1.0)


class TestQuadraticLoss:
    def test_drops_the_loss_coefficient_times_the_dynamic_pressure(self):
        """0.8 kg/s at 800 kg/m^3 through 1 cm^2 is a 40 kPa dynamic pressure."""
        resistance = line_models.QuadraticLoss(loss_coefficient=4.0, flow_area=1.0e-4)

        assert resistance.get_pressure_drop(0.8, 800.0) == pytest.approx(1.6e5)

    @pytest.mark.parametrize("flow_ratio", [0.5, 2.0, 3.0])
    def test_the_drop_scales_with_the_square_of_the_flow(self, flow_ratio):
        resistance = line_models.QuadraticLoss(loss_coefficient=4.0, flow_area=1.0e-4)

        assert resistance.get_pressure_drop(0.8 * flow_ratio, 800.0) == pytest.approx(
            flow_ratio**2 * resistance.get_pressure_drop(0.8, 800.0)
        )

    @pytest.mark.parametrize("density_ratio", [0.5, 1.25, 4.0])
    def test_the_drop_scales_inversely_with_the_density(self, density_ratio):
        resistance = line_models.QuadraticLoss(loss_coefficient=4.0, flow_area=1.0e-4)

        assert resistance.get_pressure_drop(
            0.8, 800.0 * density_ratio
        ) == pytest.approx(resistance.get_pressure_drop(0.8, 800.0) / density_ratio)

    def test_an_empty_line_loses_nothing_at_zero_flow(self):
        resistance = line_models.QuadraticLoss(loss_coefficient=4.0, flow_area=1.0e-4)

        assert resistance.get_pressure_drop(0.0, 0.0) == 0.0

    def test_rejects_a_flow_with_no_density(self):
        resistance = line_models.QuadraticLoss(loss_coefficient=4.0, flow_area=1.0e-4)

        with pytest.raises(ValueError, match="density"):
            resistance.get_pressure_drop(0.8, 0.0)

    def test_the_design_point_drops_what_it_was_built_for(self):
        resistance = line_models.QuadraticLoss.from_design_point(
            pressure_drop=2e5, mass_flow=0.83, density=725.0, flow_area=9.37e-5
        )

        assert resistance.get_pressure_drop(0.83, 725.0) == pytest.approx(2e5)
        assert resistance.flow_area == 9.37e-5

    @pytest.mark.parametrize(
        "kwargs, match",
        [
            (dict(loss_coefficient=-1.0, flow_area=1.0e-4), "loss_coefficient"),
            (dict(loss_coefficient=1.0, flow_area=0.0), "flow_area"),
        ],
    )
    def test_rejects_invalid_parameters(self, kwargs, match):
        with pytest.raises(ValueError, match=match):
            line_models.QuadraticLoss(**kwargs)

    @pytest.mark.parametrize(
        "overrides, match",
        [
            (dict(pressure_drop=-1.0), "pressure_drop"),
            (dict(mass_flow=0.0), "mass_flow"),
            (dict(density=0.0), "density"),
        ],
    )
    def test_rejects_an_invalid_design_point(self, overrides, match):
        kwargs = dict(
            pressure_drop=2e5, mass_flow=0.83, density=725.0, flow_area=9.37e-5
        )
        kwargs.update(overrides)

        with pytest.raises(ValueError, match=match):
            line_models.QuadraticLoss.from_design_point(**kwargs)


class TestFixedPressureDrop:
    @pytest.mark.parametrize("mass_flow", [0.0, 0.3, 3.0])
    def test_drops_the_same_pressure_at_every_flow(self, mass_flow):
        resistance = line_models.FixedPressureDrop(pressure_drop=2e5)

        assert resistance.get_pressure_drop(mass_flow, 800.0) == 2e5

    def test_rejects_a_negative_pressure_drop(self):
        with pytest.raises(ValueError, match="pressure_drop"):
            line_models.FixedPressureDrop(pressure_drop=-1.0)


def test_a_line_loses_nothing_by_default():
    resistance = PropellantLineFactory.build().resistance

    assert resistance.get_pressure_drop(0.8, 800.0) == 0.0


def test_the_resistance_base_cannot_be_built():
    with pytest.raises(TypeError, match="abstract"):
        line_models.LineResistance()  # type: ignore[abstract]


def test_only_the_fixed_drop_is_independent_of_the_flow():
    class LinearLoss(line_models.LineResistance):
        def get_pressure_drop(self, mass_flow: float, density: float) -> float:
            return 1e5 * mass_flow

    assert not line_models.FixedPressureDrop(pressure_drop=2e5).depends_on_flow
    assert line_models.QuadraticLoss(
        loss_coefficient=4.0, flow_area=1e-4
    ).depends_on_flow
    assert LinearLoss().depends_on_flow

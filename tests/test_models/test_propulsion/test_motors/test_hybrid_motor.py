import dataclasses

import pytest

import machwave.models.grain as grain_models
import machwave.models.nozzle_losses as nozzle_losses
import machwave.models.propellants as propellants
from tests.factories import (
    AmmoniumPerchlorateComponentFactory,
    BatesSegmentFactory,
    ConicalGrainSegmentFactory,
    FuelComponentFactory,
    HybridMotorFactory,
    HybridMotorThrustChamberFactory,
    HybridPropellantFactory,
    InjectorElementFactory,
    InjectorFactory,
    OxidizerComponentFactory,
    PropellantLineFactory,
    RegenerativeJacketSpecFactory,
    SingleLinePressureFedFeedSystemFactory,
    SinglePortGrainSegmentFactory,
    TankFactory,
)

ALL_ENDS_INHIBITED = grain_models.InhibitedSurfaces(upper_end=True, lower_end=True)


def _build_fuel_feed_system():
    return SingleLinePressureFedFeedSystemFactory.build(
        line=PropellantLineFactory.build(
            name="fuel",
            role=propellants.ComponentRole.FUEL,
            tank=TankFactory.build(
                fluid_name="Ethanol",
                volume=0.008,
                initial_fluid_mass=3.0,
                isothermal=True,
            ),
        )
    )


def test_builds_with_a_fluid_oxidizer():
    motor = HybridMotorFactory.build()
    grain_mass = motor.grain.get_propellant_mass(web_distance=0.0, ideal_density=920.0)
    tank_mass = motor.feed_system.line.tank.initial_fluid_mass
    assert motor.initial_propellant_mass == pytest.approx(tank_mass + grain_mass)
    assert motor.nozzle_loss_model.mixture_type is propellants.MixtureType.HYBRID


def test_builds_with_a_fluid_fuel():
    motor = HybridMotorFactory.build(
        propellant=HybridPropellantFactory.build(
            fluid_component=FuelComponentFactory.build(),
            solid_components=[AmmoniumPerchlorateComponentFactory.build()],
        ),
        thrust_chamber=HybridMotorThrustChamberFactory.build(
            injector=InjectorFactory.build(
                elements={"fuel": InjectorElementFactory.build()}
            )
        ),
        feed_system=_build_fuel_feed_system(),
    )
    assert motor.feed_system.line.role is propellants.ComponentRole.FUEL


def test_rejects_line_with_another_role_than_the_fluid():
    with pytest.raises(
        ValueError,
        match="'fuel' has role fuel, but the role of the fluid component is oxidizer",
    ):
        HybridMotorFactory.build(feed_system=_build_fuel_feed_system())


def test_rejects_line_with_a_regenerative_jacket():
    line = dataclasses.replace(
        HybridMotorFactory.build().feed_system.line,
        jacket=RegenerativeJacketSpecFactory.build(),
    )

    with pytest.raises(ValueError, match=f"'{line.name}' has a regenerative jacket"):
        HybridMotorFactory.build(
            feed_system=SingleLinePressureFedFeedSystemFactory.build(line=line)
        )


def test_rejects_injector_without_an_element_for_the_line():
    with pytest.raises(ValueError, match="no element for line 'oxidizer'"):
        HybridMotorFactory.build(
            thrust_chamber=HybridMotorThrustChamberFactory.build(
                injector=InjectorFactory.build(
                    elements={"fuel": InjectorElementFactory.build()}
                )
            )
        )


def test_rejects_fluid_off_its_tank_temperature():
    with pytest.raises(ValueError, match="initial_temperature of oxidizer"):
        HybridMotorFactory.build(
            propellant=HybridPropellantFactory.build(
                fluid_component=OxidizerComponentFactory.build(
                    initial_temperature=290.0
                )
            )
        )


def test_rejects_loss_model_of_another_mixture_type():
    with pytest.raises(ValueError, match="does not match propellant"):
        HybridMotorFactory.build(
            nozzle_loss_model=nozzle_losses.presets.no_loss_model(
                mixture_type=propellants.MixtureType.BILIQUID
            )
        )


class TestGrain:
    def test_accepts_identical_segments(self):
        grain = grain_models.Grain(
            segments=[
                SinglePortGrainSegmentFactory.build(length=0.1),
                SinglePortGrainSegmentFactory.build(length=0.1),
            ]
        )
        assert HybridMotorFactory.build(grain=grain).grain is grain

    def test_rejects_different_segments(self):
        with pytest.raises(
            grain_models.GrainGeometryError, match="Segment 2 'port_diameter'"
        ):
            HybridMotorFactory.build(
                grain=grain_models.Grain(
                    segments=[
                        SinglePortGrainSegmentFactory.build(port_diameter=0.020),
                        SinglePortGrainSegmentFactory.build(port_diameter=0.025),
                    ]
                )
            )

    def test_rejects_cross_section_varying_along_the_length(self):
        with pytest.raises(
            grain_models.GrainGeometryError, match="constant cross section"
        ):
            HybridMotorFactory.build(
                grain=grain_models.Grain(
                    segments=[
                        ConicalGrainSegmentFactory.build(
                            inhibited_surfaces=ALL_ENDS_INHIBITED
                        )
                    ]
                )
            )

    @pytest.mark.parametrize(
        "segment",
        [
            BatesSegmentFactory.build(),
            SinglePortGrainSegmentFactory.build(
                inhibited_surfaces=grain_models.InhibitedSurfaces(upper_end=True)
            ),
        ],
        ids=["both ends", "lower end"],
    )
    def test_rejects_exposed_end_faces(self, segment):
        with pytest.raises(
            grain_models.GrainGeometryError, match="end faces must be inhibited"
        ):
            HybridMotorFactory.build(grain=grain_models.Grain(segments=[segment]))

    @pytest.mark.parametrize("inner_surface", [False, True])
    def test_rejects_burning_outer_surface(self, inner_surface):
        segment = SinglePortGrainSegmentFactory.build(
            inhibited_surfaces=grain_models.InhibitedSurfaces(
                outer_surface=False,
                inner_surface=inner_surface,
                upper_end=True,
                lower_end=True,
            )
        )
        with pytest.raises(grain_models.GrainGeometryError, match="port wall alone"):
            HybridMotorFactory.build(grain=grain_models.Grain(segments=[segment]))

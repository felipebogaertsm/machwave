import machwave.models.feed_systems as feed_systems
import machwave.models.grain as grain_models
import machwave.models.nozzle_losses as nozzle_losses
import machwave.models.propellants as propellants
import machwave.models.thrust_chamber as thrust_chamber_models

from . import base as motor_base


class HybridMotor(
    motor_base.Motor[
        propellants.HybridPropellant,
        thrust_chamber_models.HybridMotorThrustChamber,
    ]
):
    """
    Hybrid rocket motor with a solid grain and one fluid propellant line.

    The fluid is the oxidizer or the fuel. The grain burns on its port wall alone, and
    all of it regresses by a single web distance.
    """

    def __init__(
        self,
        grain: grain_models.Grain,
        propellant: propellants.HybridPropellant,
        thrust_chamber: thrust_chamber_models.HybridMotorThrustChamber,
        feed_system: feed_systems.SingleLinePressureFedFeedSystem,
        characteristic_velocity_efficiency: float = 0.95,
        nozzle_loss_model: nozzle_losses.NozzleLossModel | None = None,
    ) -> None:
        """
        Initialize a hybrid rocket motor.

        Args:
            grain: Grain of identical segments with a constant cross section, where
                only the port wall is not inhibited.
            propellant: Hybrid propellant properties (fluid + solid).
            thrust_chamber: Thrust chamber assembly (nozzle, combustion chamber,
                injector).
            feed_system: Feed system of the fluid component.
            characteristic_velocity_efficiency: Ratio of the real to the ideal
                characteristic velocity (0, 1].
            nozzle_loss_model: Nozzle loss model.

        Raises:
            ValueError: If the line does not have the role of the fluid component, if
                it has a regenerative jacket, if the injector has no element for it, or
                if the fluid component's initial temperature differs from the loading
                temperature of the tank.
            GrainGeometryError: If the segments differ, have a cross section that
                varies along the length, have an exposed end face or outer surface, or
                have an inhibited port wall.
        """
        super().__init__(
            propellant,
            thrust_chamber,
            characteristic_velocity_efficiency,
            nozzle_loss_model=nozzle_loss_model
            or nozzle_losses.presets.constant_efficiency_loss_model(
                mixture_type=propellants.MixtureType.HYBRID
            ),
        )
        self.grain = grain
        self.feed_system = feed_system
        self._validate_line()
        feed_system.check_component_temperatures(propellant.components)
        self._validate_grain()

    def _validate_line(self) -> None:
        line = self.feed_system.line
        fluid_role = self.propellant.fluid_component.role
        if line.role != fluid_role:
            raise ValueError(
                f"line '{line.name}' has role {line.role}, but the role of the fluid "
                f"component is {fluid_role}"
            )
        if line.jacket is not None:
            raise ValueError(
                f"line '{line.name}' has a regenerative jacket, which a hybrid motor "
                "does not support"
            )
        injector_elements = self.thrust_chamber.injector.elements
        if line.name not in injector_elements:
            raise ValueError(
                f"the injector has no element for line '{line.name}', got "
                f"{list(injector_elements)}"
            )

    def _validate_grain(self) -> None:
        for number, segment in enumerate(self.grain.segments, start=1):
            if not isinstance(segment, grain_models.GrainSegment2D):
                raise grain_models.GrainGeometryError(
                    "A hybrid grain needs a constant cross section along its length, "
                    f"got segment {number} of type {type(segment).__name__}"
                )
            if segment.exposed_end_count > 0:
                raise grain_models.GrainGeometryError(
                    "Hybrid grain end faces must be inhibited, got "
                    f"{segment.exposed_end_count} exposed on segment {number}"
                )
            inhibited_surfaces = segment.inhibited_surfaces
            if inhibited_surfaces.inner_surface or not inhibited_surfaces.outer_surface:
                raise grain_models.GrainGeometryError(
                    "A hybrid grain must burn on its port wall alone, got "
                    f"{inhibited_surfaces} on segment {number}"
                )

        mismatches = self.grain.get_segment_mismatches()
        if mismatches:
            raise grain_models.GrainGeometryError(
                "Hybrid grain segments must be identical. " + ". ".join(mismatches)
            )

    def get_free_chamber_volume(self, grain_volume: float) -> float:
        """
        Return the chamber volume the grain does not fill.

        Args:
            grain_volume: Volume of the solid left in the grain [m^3].

        Returns:
            Free chamber volume [m^3].
        """
        return self.thrust_chamber.combustion_chamber.internal_volume - grain_volume

    @property
    def initial_propellant_mass(self) -> float:
        """Return the initial propellant mass, fluid and solid [kg]."""
        return self.feed_system.get_initial_propellant_mass() + (
            self.grain.get_propellant_mass(
                web_distance=0.0, ideal_density=self.propellant.ideal_solid_density
            )
        )

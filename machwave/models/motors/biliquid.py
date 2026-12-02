import math

import machwave.models.feed_systems.base as feed_system_base
import machwave.models.nozzle_losses as nozzle_losses
import machwave.models.propellants as propellants
import machwave.models.thrust_chamber as thrust_chamber_models

from . import base as motor_base


class BiliquidEngine(
    motor_base.Motor[
        propellants.BiliquidPropellant,
        thrust_chamber_models.BiliquidEngineThrustChamber,
    ]
):
    """Biliquid rocket engine with a bipropellant feed system."""

    def __init__(
        self,
        propellant: propellants.BiliquidPropellant,
        thrust_chamber: thrust_chamber_models.BiliquidEngineThrustChamber,
        feed_system: feed_system_base.FeedSystem,
        characteristic_velocity_efficiency: float = 0.95,
        nozzle_loss_model: nozzle_losses.NozzleLossModel | None = None,
    ) -> None:
        """
        Initialize a biliquid rocket engine.

        Args:
            propellant: Biliquid propellant properties (oxidizer + fuel).
            thrust_chamber: Thrust chamber assembly (nozzle, combustion chamber,
                injector).
            feed_system: Propellant feed system (tanks, lines, pumps or
                pressurization).
            characteristic_velocity_efficiency: Ratio of the real to the ideal
                characteristic velocity (0, 1].
            nozzle_loss_model: Nozzle loss model.

        Raises:
            ValueError: If a propellant component's initial temperature differs from
                the loading temperature of the tank on its line.
        """
        super().__init__(
            propellant,
            thrust_chamber,
            characteristic_velocity_efficiency,
            nozzle_loss_model=nozzle_loss_model
            or nozzle_losses.presets.constant_efficiency_loss_model(
                mixture_type=propellants.MixtureType.BILIQUID
            ),
        )
        self.feed_system = feed_system
        self._validate_component_temperatures()

    def _validate_component_temperatures(self) -> None:
        """
        Check that CEA sees each component at the temperature its tank is loaded at.

        Raises:
            ValueError: If a component's initial temperature differs from the loading
                temperature of the tank on a line with the same role.
        """
        for line in self.feed_system.lines.values():
            for component in self.propellant.components:
                if component.role != line.role:
                    continue
                if not math.isclose(
                    component.initial_temperature, line.tank.temperature
                ):
                    raise ValueError(
                        f"initial_temperature of {component.role} "
                        f"'{component.name}' must equal the loading temperature of "
                        f"the tank on line '{line.name}', "
                        f"{line.tank.temperature} K, got "
                        f"{component.initial_temperature} K"
                    )

    @property
    def initial_propellant_mass(self) -> float:
        """Return the initial propellant mass [kg]."""
        return self.feed_system.get_initial_propellant_mass()

import math
from abc import ABC, abstractmethod
from typing import Generic, TypeVar

import machwave.models.feed_systems.base as feed_system_base
import machwave.models.nozzle_losses as nozzle_losses
import machwave.models.propellants as propellants
import machwave.models.thrust_chamber as thrust_chamber_models

P = TypeVar("P", bound=propellants.Propellant)
T = TypeVar("T", bound=thrust_chamber_models.ThrustChamber)


def check_component_temperatures(
    propellant: propellants.Propellant, feed_system: feed_system_base.FeedSystem
) -> None:
    """
    Check that CEA sees each component at the temperature its tank is loaded at.

    Args:
        propellant: Propellant whose components are fed or cast.
        feed_system: Feed system of the motor.

    Raises:
        ValueError: If a component's initial temperature differs from the loading
            temperature of the tank on a line with the same role.
    """
    for line in feed_system.lines.values():
        for component in propellant.components:
            if component.role != line.role:
                continue
            if not math.isclose(component.initial_temperature, line.tank.temperature):
                raise ValueError(
                    f"initial_temperature of {component.role} "
                    f"'{component.name}' must equal the loading temperature of "
                    f"the tank on line '{line.name}', "
                    f"{line.tank.temperature} K, got "
                    f"{component.initial_temperature} K"
                )


class Motor(Generic[P, T], ABC):
    """Abstract rocket motor/engine for solid, hybrid, or biliquid systems."""

    def __init__(
        self,
        propellant: P,
        thrust_chamber: T,
        characteristic_velocity_efficiency: float = 0.95,
        nozzle_loss_model: nozzle_losses.NozzleLossModel | None = None,
    ) -> None:
        """
        Initialize attributes common to any motor or engine.

        Args:
            propellant: Propellant used in the motor.
            thrust_chamber: Thrust chamber of the motor.
            characteristic_velocity_efficiency: Ratio of the real to the ideal
                characteristic velocity (0, 1].
            nozzle_loss_model: Nozzle thrust coefficient loss model. Motor
                subclasses supply an engine-appropriate default.

        Raises:
            ValueError: If `characteristic_velocity_efficiency` is not in (0, 1], if
                `nozzle_loss_model` is missing, or if its mixture type does not
                match the propellant.
        """
        self._check_characteristic_velocity_efficiency(
            characteristic_velocity_efficiency
        )

        if nozzle_loss_model is None:
            raise ValueError(
                "nozzle_loss_model must be provided; motor subclasses supply a default."
            )

        if nozzle_loss_model.mixture_type != propellant.mixture_type:
            raise ValueError(
                "nozzle_loss_model mixture type "
                f"{nozzle_loss_model.mixture_type} does not match propellant "
                f"mixture type {propellant.mixture_type}."
            )

        self.propellant = propellant
        self.thrust_chamber = thrust_chamber
        self.characteristic_velocity_efficiency = characteristic_velocity_efficiency
        self.nozzle_loss_model = nozzle_loss_model

    def get_characteristic_velocity(
        self, ideal_characteristic_velocity: float
    ) -> float:
        """
        Get the real characteristic velocity, the ideal one derated by the efficiency.

        Args:
            ideal_characteristic_velocity: Ideal characteristic velocity of the
                chamber products [m/s].

        Returns:
            Real characteristic velocity [m/s].

        Raises:
            ValueError: If `characteristic_velocity_efficiency` is not in (0, 1].
        """
        self._check_characteristic_velocity_efficiency(
            self.characteristic_velocity_efficiency
        )
        return self.characteristic_velocity_efficiency * ideal_characteristic_velocity

    @staticmethod
    def _check_characteristic_velocity_efficiency(efficiency: float) -> None:
        """
        Reject a characteristic velocity efficiency outside (0, 1].

        Args:
            efficiency: Ratio of the real to the ideal characteristic velocity.

        Raises:
            ValueError: If the efficiency is not in (0, 1].
        """
        if not 0.0 < efficiency <= 1.0:
            raise ValueError(
                "Characteristic velocity efficiency must be in (0, 1], got "
                f"{efficiency}."
            )

    @property
    @abstractmethod
    def initial_propellant_mass(self) -> float:
        """Return the initial propellant mass [kg]."""
        pass

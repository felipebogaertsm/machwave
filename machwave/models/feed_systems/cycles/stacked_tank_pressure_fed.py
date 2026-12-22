from collections.abc import Mapping, Sequence
from typing import cast

import numpy as np
import numpy.typing as npt

import machwave.core.geometric as geometric
import machwave.models.feed_systems.base as feed_system_base
import machwave.models.feed_systems.lines as line_models
import machwave.models.feed_systems.tank as tank
import machwave.models.propellants.components as propellant_components


class StackedTankPressureFedFeedSystem(feed_system_base.FeedSystem):
    """
    Pressure-fed feed system whose propellant tanks are stacked vertically.

    The tank at the top of the stack pressurizes every tank below it through a
    piston, so one tank sets the pressure the whole system runs on.

    As the lines below the piston drain, the fluid at the top of the stack fills its
    tank volume plus the liquid volume pushed out below. The top tank does boundary
    work on the piston. Tanks below the piston must be isothermal, because they stay
    liquid-full at their loading temperature. Every tank is self-pressurized.

    The stack is one bore. The lines below the piston fill it from its aft end, each
    a liquid column, and the top of the stack fills it from the piston forward.

    References:
        Cengel, Y. A., & Boles, M. A. (2015). Thermodynamics: An Engineering
        Approach, 8th ed., Ch. 5.
    """

    def __init__(
        self,
        lines: Sequence[line_models.PropellantLine],
        pressurizing_line: str,
        piston_loss: float = 0.0,
        stack_placement: line_models.TankPlacement | None = None,
    ):
        """
        Initialize the StackedTankPressureFedFeedSystem.

        Args:
            lines: Propellant lines the system feeds, one per propellant.
            pressurizing_line: Name of the line at the top of the stack, whose
                tank pressure drives every line.
            piston_loss: Pressure loss across the piston [Pa], taken by every
                line below the top of the stack.
            stack_placement: Bore of the stack and the position of its aft end.
                Optional. The internal ballistics simulation does not use it.

        Raises:
            ValueError: If the pressurizing line is not one of the lines, if the
                piston loss is negative, if a tank below the piston is not
                isothermal, if a tank is not self-pressurized, or if a line has a tank
                placement of its own.
        """
        super().__init__(lines)

        self.pressurizing_line = pressurizing_line
        self.piston_loss = piston_loss
        self.stack_placement = stack_placement

        placed_lines = [line.name for line in lines if line.tank_placement is not None]
        if placed_lines:
            raise ValueError(
                f"lines {placed_lines} have a tank_placement, but the tanks of a "
                "stack share one bore; place it with stack_placement"
            )

        self._validate_pressure_losses()

        regulated_lines = [
            line.name for line in lines if not isinstance(line.tank, tank.Tank)
        ]
        if regulated_lines:
            raise ValueError(
                f"lines {regulated_lines} have a regulated tank, but the top of a "
                "stack pressurizes itself and every tank below it; use "
                "PressureFedFeedSystem"
            )

        for name in self._lower_line_names:
            if not self.lines[name].tank.isothermal:
                raise ValueError(
                    f"line {name!r} is below the piston, which holds it "
                    "liquid-full at its loading temperature; its tank must be "
                    "built with isothermal=True"
                )

    @classmethod
    def from_oxidizer_and_fuel(
        cls,
        *,
        oxidizer_tank: tank.Tank,
        fuel_tank: tank.Tank,
        piston_loss: float = 0.0,
        oxidizer_line_resistance: line_models.LineResistance = (
            line_models.LOSSLESS_LINE
        ),
        fuel_line_resistance: line_models.LineResistance = line_models.LOSSLESS_LINE,
        stack_placement: line_models.TankPlacement | None = None,
    ) -> "StackedTankPressureFedFeedSystem":
        """
        Build the two-line system a biliquid engine runs on.

        The oxidizer sits at the top of the stack and pressurizes the fuel
        through the piston. The lines are named "oxidizer" and "fuel", which is
        how the injector and the simulation state key them.

        Args:
            oxidizer_tank: Tank the oxidizer line draws from.
            fuel_tank: Tank the fuel line draws from.
            piston_loss: Pressure loss across the piston [Pa].
            oxidizer_line_resistance: Hydraulic resistance of the oxidizer line.
                Defaults to a zero fixed pressure drop.
            fuel_line_resistance: Hydraulic resistance of the fuel line. Defaults to
                a zero fixed pressure drop.
            stack_placement: Bore of the stack and the position of its aft end,
                where the fuel sits.

        Raises:
            ValueError: If the piston loss is negative.
        """
        return cls(
            lines=[
                line_models.PropellantLine(
                    name="oxidizer",
                    role=propellant_components.ComponentRole.OXIDIZER,
                    tank=oxidizer_tank,
                    resistance=oxidizer_line_resistance,
                ),
                line_models.PropellantLine(
                    name="fuel",
                    role=propellant_components.ComponentRole.FUEL,
                    tank=fuel_tank,
                    resistance=fuel_line_resistance,
                ),
            ],
            pressurizing_line="oxidizer",
            piston_loss=piston_loss,
            stack_placement=stack_placement,
        )

    def _validate_pressure_losses(self) -> None:
        if self.pressurizing_line not in self.lines:
            raise ValueError(
                f"pressurizing_line {self.pressurizing_line!r} is not one of the "
                f"lines, got {list(self.lines)}"
            )

        if self.piston_loss < 0.0:
            raise ValueError(
                f"piston_loss must be non-negative, got {self.piston_loss}"
            )

    @property
    def _lower_line_names(self) -> tuple[str, ...]:
        """Names of the lines below the piston, in the order they were given."""
        return tuple(name for name in self.lines if name != self.pressurizing_line)

    def get_tank_volumes(self, fluid_masses: Mapping[str, float]) -> dict[str, float]:
        """
        Return the volume the fluid of every line fills [m^3].

        A line below the piston fills the volume of its liquid. The top of the
        stack fills its tank volume plus the liquid volume pushed out below it.

        Args:
            fluid_masses: Fluid mass of every line [kg], keyed by line name.

        Returns:
            Volume of every line's fluid [m^3], keyed by line name.
        """
        volumes: dict[str, float] = {}
        swept_volume = 0.0
        for name in self._lower_line_names:
            lower_tank = cast(tank.Tank, self.lines[name].tank)
            liquid_density = lower_tank.saturated_liquid_density
            volumes[name] = fluid_masses[name] / liquid_density
            swept_volume += (
                lower_tank.initial_fluid_mass - fluid_masses[name]
            ) / liquid_density

        volumes[self.pressurizing_line] = (
            self.lines[self.pressurizing_line].tank.volume + swept_volume
        )
        return volumes

    def get_propellant_mass_properties(
        self, tank_states: Mapping[str, tank.TankFluidState]
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """
        Return the center of gravity and inertia of the propellant in the stack.

        The lines below the piston stack up from the aft end of the bore in the order
        they were given, each filling the volume of its liquid. The piston sits ahead
        of them, and the top of the stack fills the bore forward of it.

        Args:
            tank_states: Tank fluid state of every line, keyed by line name, from
                `get_tank_states`.

        Returns:
            The center of gravity [m] in the engine frame, measured from the nozzle
            exit with positive x pointing toward the injector, and the 3x3 inertia
            tensor about it [kg-m^2]. With no stack placement or every tank empty,
            the center of gravity is NaN and the inertia zero.
        """
        stack_placement = self.stack_placement
        if stack_placement is None:
            return np.full(3, np.nan), np.zeros((3, 3), dtype=np.float64)

        bore_area = geometric.get_circle_area(stack_placement.inner_diameter)
        aft_end = stack_placement.nozzle_exit_to_aft_end_distance
        placements = {}
        for name in (*self._lower_line_names, self.pressurizing_line):
            placements[name] = line_models.TankPlacement(
                inner_diameter=stack_placement.inner_diameter,
                nozzle_exit_to_aft_end_distance=aft_end,
            )
            aft_end += tank_states[name].volume / bore_area
        return self._combine_line_mass_properties(tank_states, placements)

    def get_head_pressures(
        self, tank_states: Mapping[str, tank.TankFluidState]
    ) -> dict[str, float]:
        """
        Return the pressure at the head of every line [Pa].

        The top line gets its tank pressure at the volume the piston has swept to.
        Every line below the piston takes the piston pressure loss.

        Args:
            tank_states: Tank fluid state of every line, keyed by line name, from
                `get_tank_states`.

        Returns:
            Line head pressure of every line [Pa], keyed by line name.
        """
        stack_pressure = tank_states[self.pressurizing_line].pressure

        return {
            name: stack_pressure
            - (0.0 if name == self.pressurizing_line else self.piston_loss)
            for name in self.lines
        }

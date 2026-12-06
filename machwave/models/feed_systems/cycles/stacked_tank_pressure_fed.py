from collections.abc import Mapping, Sequence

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
    liquid-full at their loading temperature.

    References:
        Cengel, Y. A., & Boles, M. A. (2015). Thermodynamics: An Engineering
        Approach, 8th ed., Ch. 5.
    """

    def __init__(
        self,
        lines: Sequence[line_models.PropellantLine],
        pressurizing_line: str,
        piston_loss: float = 0.0,
    ):
        """
        Initialize the StackedTankPressureFedFeedSystem.

        Args:
            lines: Propellant lines the system feeds, one per propellant.
            pressurizing_line: Name of the line at the top of the stack, whose
                tank pressure drives every line.
            piston_loss: Pressure loss across the piston [Pa], taken by every
                line below the top of the stack.

        Raises:
            ValueError: If the pressurizing line is not one of the lines, if the
                piston loss is negative, or if a tank below the piston is not
                isothermal.
        """
        super().__init__(lines)

        self.pressurizing_line = pressurizing_line
        self.piston_loss = piston_loss

        self._validate_pressure_losses()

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
        oxidizer_tank_placement: line_models.TankPlacement | None = None,
        fuel_tank_placement: line_models.TankPlacement | None = None,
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
            oxidizer_tank_placement: Geometry and position of the oxidizer tank.
            fuel_tank_placement: Geometry and position of the fuel tank.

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
                    tank_placement=oxidizer_tank_placement,
                ),
                line_models.PropellantLine(
                    name="fuel",
                    role=propellant_components.ComponentRole.FUEL,
                    tank=fuel_tank,
                    resistance=fuel_line_resistance,
                    tank_placement=fuel_tank_placement,
                ),
            ],
            pressurizing_line="oxidizer",
            piston_loss=piston_loss,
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
            lower_tank = self.lines[name].tank
            liquid_density = lower_tank.saturated_liquid_density
            volumes[name] = fluid_masses[name] / liquid_density
            swept_volume += (
                lower_tank.initial_fluid_mass - fluid_masses[name]
            ) / liquid_density

        volumes[self.pressurizing_line] = (
            self.lines[self.pressurizing_line].tank.volume + swept_volume
        )
        return volumes

    def get_head_pressures(
        self, line_states: Mapping[str, line_models.LineState]
    ) -> dict[str, float]:
        """
        Return the pressure at the head of every line [Pa].

        The top line gets its tank pressure at the volume the piston has swept to.
        Every line below the piston takes the piston pressure loss.

        Args:
            line_states: Fluid mass and internal energy of every line, keyed by
                line name.

        Returns:
            Line head pressure of every line [Pa], keyed by line name.
        """
        pressurizing_state = line_states[self.pressurizing_line]
        top_volume = self.get_tank_volumes(
            {name: state.fluid_mass for name, state in line_states.items()}
        )[self.pressurizing_line]
        stack_pressure = self.lines[self.pressurizing_line].tank.get_pressure(
            pressurizing_state.fluid_mass,
            pressurizing_state.internal_energy,
            volume=top_volume,
        )

        return {
            name: stack_pressure
            - (0.0 if name == self.pressurizing_line else self.piston_loss)
            for name in self.lines
        }

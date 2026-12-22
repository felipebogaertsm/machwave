import machwave.models.feed_systems.cycles.pressure_fed as pressure_fed
import machwave.models.feed_systems.lines as line_models
import machwave.models.feed_systems.tank as tank
import machwave.models.propellants.components as propellant_components


class SingleLinePressureFedFeedSystem(pressure_fed.PressureFedFeedSystem):
    """
    Pressure-fed feed system delivering a single propellant line.

    The one-line case of the pressure-fed cycle, which an oxidizer-only hybrid feed
    and a monoliquid engine both run on.
    """

    def __init__(self, line: line_models.PropellantLine):
        """
        Initialize the SingleLinePressureFedFeedSystem.

        Args:
            line: The propellant line the system feeds.
        """
        super().__init__([line])

    @classmethod
    def from_oxidizer_tank(
        cls,
        *,
        oxidizer_tank: tank.PropellantTank,
        line_resistance: line_models.LineResistance = line_models.LOSSLESS_LINE,
    ) -> "SingleLinePressureFedFeedSystem":
        """
        Build the oxidizer-only system a hybrid motor runs on.

        Args:
            oxidizer_tank: Tank the oxidizer line draws from.
            line_resistance: Hydraulic resistance of the oxidizer line. Defaults to
                a zero fixed pressure drop.
        """
        return cls(
            line=line_models.PropellantLine(
                name="oxidizer",
                role=propellant_components.ComponentRole.OXIDIZER,
                tank=oxidizer_tank,
                resistance=line_resistance,
            )
        )

    @property
    def line(self) -> line_models.PropellantLine:
        """The one line the system feeds."""
        return next(iter(self.lines.values()))

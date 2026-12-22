from collections.abc import Mapping

import machwave.models.feed_systems.base as feed_system_base
import machwave.models.feed_systems.tank as tank


class PressureFedFeedSystem(feed_system_base.FeedSystem):
    """
    Pressure-fed feed system whose lines each run on the pressure of their own tank.

    The tanks do not affect each other. Each one is self-pressurized or held at a
    setpoint by a regulator.
    """

    def get_head_pressures(
        self, tank_states: Mapping[str, tank.TankFluidState]
    ) -> dict[str, float]:
        """
        Return the tank pressure of every line [Pa], keyed by line name.

        Args:
            tank_states: Tank fluid state of every line, keyed by line name.
        """
        return {name: tank_states[name].pressure for name in self.lines}

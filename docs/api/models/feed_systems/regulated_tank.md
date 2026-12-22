# models.feed_systems.regulated_tank

!!! note "Requires the `liquid` extra"
    `pip install machwave[liquid]`. Constructing an `IdealPressureRegulator` or a `RegulatedTank` without it raises an `ImportError` naming that command.

A tank of subcooled liquid held at a set pressure by inert gas.
`RegulatedTank` shares the `PropellantTank` interface with the self-pressurized [`Tank`][machwave.models.feed_systems.tank.Tank], so a [`PropellantLine`][machwave.models.feed_systems.lines.PropellantLine] takes either.
Its `IdealPressureRegulator` gives the setpoint, the pressurant and the temperature the gas is delivered at.
The simulation result reports the gas delivered to each tank in `pressurant_mass_per_line`.

::: machwave.models.feed_systems.regulated_tank

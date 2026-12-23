# models.feed_systems.regulated_tank

!!! note "Requires the `liquid` extra"
    `pip install machwave[liquid]`. Constructing a pressurant supply or a `RegulatedTank` without it raises an `ImportError` naming that command.

A tank of subcooled liquid held at a set pressure by inert gas.
`RegulatedTank` shares the `PropellantTank` interface with the self-pressurized [`Tank`][machwave.models.feed_systems.tank.Tank], so a [`PropellantLine`][machwave.models.feed_systems.lines.PropellantLine] takes either.
Its `PressureRegulator` gives the setpoint, the droop, the supply pressure effect and the [supply](pressurant.md) the gas comes from.
The simulation result reports the gas delivered to each propellant tank in `pressurant_mass_per_line`, the first time each regulator is fully open in `regulation_end_time_per_line`, and the gas left in the pressurant tank in `pressurant_tank_pressure_per_line` and `pressurant_tank_temperature_per_line`.

::: machwave.models.feed_systems.regulated_tank

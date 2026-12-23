# models.feed_systems.pressurant

!!! note "Requires the `liquid` extra"
    `pip install machwave[liquid]`. Constructing a supply without it raises an `ImportError` naming that command.

The supply a pressure regulator takes its gas from.
`UnlimitedPressurantSupply` never runs out, and `PressurantTank` is a high-pressure tank whose gas expands at constant entropy as it empties and at constant enthalpy across a regulator.
A `PressurantTank`, also called a pressurant bottle, stores only inert gas.
Propellant is stored in a [`RegulatedTank`][machwave.models.feed_systems.regulated_tank.RegulatedTank] or a [`Tank`][machwave.models.feed_systems.tank.Tank].
Regulators given the same supply object draw from it together, so one pressurant tank can feed several propellant tanks.

::: machwave.models.feed_systems.pressurant

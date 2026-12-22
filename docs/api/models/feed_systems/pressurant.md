# models.feed_systems.pressurant

!!! note "Requires the `liquid` extra"
    `pip install machwave[liquid]`. Constructing a supply without it raises an `ImportError` naming that command.

The supply a pressure regulator takes its gas from.
`UnlimitedPressurantSupply` never runs out, and `PressurantBottle` expands at constant entropy as it empties.
Regulators given the same supply object draw from it together, so one bottle can feed several tanks.

::: machwave.models.feed_systems.pressurant

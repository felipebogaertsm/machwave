# models.propellants.categories

Propellant type classes.

- `SolidPropellant` — Defined by component mass fractions, pre-computed or CEA-evaluated thermochemical properties, and a `burn_rate_map` encoding St. Robert’s law coefficients ($r = a \cdot P_0^n$) across pressure ranges. Call `get_burn_rate(P_0)` to obtain instantaneous regression rate.
- `BiliquidPropellant` — Defined by exactly two components (oxidizer + fuel) and an O/F mass ratio. Thermochemical properties are evaluated at the specified O/F.
- `HybridPropellant` — Defined by one fluid component, a solid of one or more components with the opposite role, and the coefficients of the regression rate law ($r = a \cdot G_{fluid}^n$) with the fluid mass flux range they were fitted to. Call `get_regression_rate(fluid_mass_flux)` to obtain the regression rate of the solid. Thermochemical properties need a `mixture_ratio` on every call.

`SolidPropellant` and `HybridPropellant` hold their solid components in a `SolidMixture`, which checks the mass fractions and gives the ideal density.

All extend the `Propellant` base class and implement `evaluate(chamber_pressure, expansion_ratio, mixture_ratio=None)` to return a `ThermochemicalProperties` dataclass. A `SolidPropellant` carrying pre-computed properties returns them directly and needs no thermochemistry solver; every other path evaluates through CEA and needs the `cea` extra. The optional `mixture_ratio` overrides the propellant's stored ratio per-call — `BiliquidEngineState` uses this to feed the live $\dot{m}_{ox} / \dot{m}_{fuel}$ each step.

::: machwave.models.propellants.categories

# models.propellants

Propellant definition and thermochemical evaluation. A propellant is built from `PropellantComponent` instances (each with a chemical formula, density, enthalpy, and role), then evaluated at operating conditions via NASA CEA to obtain γ, molecular weight, adiabatic flame temperature, Isp, and condensed phase content.

!!! note "Composition-derived evaluation requires the `cea` extra"
    The bundled solid formulations carry pre-computed thermochemical properties and evaluate without it. Deriving properties from composition — every biliquid and hybrid propellant, and any solid built without a `properties` block — needs `pip install machwave[cea]`.

How a propellant is assembled and how its properties reach the simulation loop is explained in
[Propellants](../../explanations/propellants.md).

Submodules:

- [categories](propellants/categories.md) — `SolidPropellant` (with St. Robert’s burn rate law), `BiliquidPropellant` (with O/F ratio) and `HybridPropellant` (with the regression rate law)
- [formulations](propellants/formulations.md) — Ready-to-use propellant instances and JSON loader

::: machwave.models.propellants

# core.solvers

Numerical ODE solvers used by the simulation engine.

`rk4.integrate_scalar_ode` integrates a scalar ODE over an interval.
It subcycles the interval into classical fourth-order Runge-Kutta substeps of at most one time constant each.
The chamber pressure integration in [Integrating the Chamber Pressure](../../explanations/mass_balance.md#integrating-the-chamber-pressure) explains why.
`rk4.step_ode_system` takes one classical fourth-order Runge-Kutta step for a system of variables.

::: machwave.core.solvers.rk4

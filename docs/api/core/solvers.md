# core.solvers

Numerical ODE solvers used by the simulation engine.

`rk4.integrate_scalar_ode` integrates a scalar ODE over an interval in equal classical fourth-order Runge-Kutta steps of at most one time constant each.
[Integrating the Chamber Pressure](../../explanations/mass_balance.md#integrating-the-chamber-pressure) explains the limit.
`rk4.step_ode_system` takes one classical fourth-order Runge-Kutta step for a system of variables.

::: machwave.core.solvers.rk4

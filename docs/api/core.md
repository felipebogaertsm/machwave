# Core

The engineering math layer. Contains unit conversions, geometric primitives (circle/cylinder areas, contour extraction), compressible and incompressible flow relations, nozzle performance calculations, and mechanical properties (CoG, inertia tensors).

Submodules:

- [compressible_flow](core/compressible_flow.md) — Isentropic relations, thrust coefficients, nozzle loss models
- [mass_balance](core/mass_balance.md) — Chamber-pressure ODE shared by solid motors and biliquid engines
- [performance](core/performance.md) — Ideal characteristic velocity, total and specific impulse
- [solvers](core/solvers.md) — RK4 ODE solver
- [two_phase_flow](core/two_phase_flow.md) — Homogeneous equilibrium and Dyer orifice mass flux

::: machwave.core

# Core

The engineering math layer. Contains unit conversions, geometric primitives (circle/cylinder areas, contour extraction), compressible and incompressible flow relations, nozzle performance calculations, and mechanical properties (CoG, inertia tensors).

Submodules:

- [compressible_flow](core/compressible_flow.md) — Isentropic relations, thrust coefficients, nozzle loss models
- [erosive_burning](core/erosive_burning.md) — Mass flux and port-to-throat area ratio limits for non-erosive burning
- [mass_balance](core/mass_balance.md) — Chamber-pressure ODE shared by solid motors and biliquid engines
- [performance](core/performance.md) — Characteristic velocity, total and specific impulse
- [solvers](core/solvers.md) — RK4 ODE solver

::: machwave.core

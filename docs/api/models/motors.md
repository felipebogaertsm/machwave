# models.motors

Top-level motor/engine definitions that assemble all physical sub-components into a complete propulsion unit.

- `SolidMotor` — Combines a `Grain`, `SolidPropellant`, and `SolidMotorThrustChamber`. Provides launch/dry mass, free chamber volume, CoG (mass-weighted across grain and hardware), and thrust coefficient with loss corrections.
- `BiliquidEngine` — Combines a `BiliquidPropellant`, `BiliquidEngineThrustChamber`, and `FeedSystem`. Tracks CoG shift as propellant is consumed from the tanks.
- `HybridMotor` — Combines a `Grain`, `HybridPropellant`, `HybridMotorThrustChamber`, and `SingleLinePressureFedFeedSystem`. The fluid is the oxidizer or the fuel. The grain takes identical segments with a constant cross section that burn on the port wall alone. `InternalBallisticsSimulation` does not run it yet.

All inherit from the generic `Motor[P, T]` base class. A motor instance is the primary input to `InternalBallisticsSimulation`.

::: machwave.models.motors

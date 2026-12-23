# models.feed_systems

Feed-system models for liquid-fed rocket engines. The package describes how
propellant is delivered from the tanks to the combustion chamber, and is
organised around three concerns:

| Concern | Where it lives | What it contains |
| --- | --- | --- |
| Contract | `feed_systems.base` | The abstract [`FeedSystem`][machwave.models.feed_systems.base.FeedSystem] interface every cycle must satisfy. |
| Cycle implementations | [`feed_systems.cycles`](feed_systems/cycles.md) | One module per cycle topology (pressure-fed today; electric-pump, gas-generator, expander, staged-combustion to follow). |
| Shared component descriptions | [`feed_systems.components`](feed_systems/components.md) | Static descriptions of pumps, turbines, gas generators, regenerative jackets, plus a tabulated-curve helper that cycle implementations consume. |
| Tank thermodynamics | [`feed_systems.tank`](feed_systems/tank.md) | Two-phase tank model backed by CoolProp (`liquid` extra). |
| Pressurant supply | [`feed_systems.pressurant`](feed_systems/pressurant.md) | Unlimited supply or high-pressure tank of inert gas behind a pressure regulator (`liquid` extra). |
| Regulated tank | [`feed_systems.regulated_tank`](feed_systems/regulated_tank.md) | Tank held at a setpoint by an ideal pressure regulator (`liquid` extra). |
| Propellant lines | `feed_systems.lines` | The [`PropellantLine`][machwave.models.feed_systems.lines.PropellantLine] a feed system delivers — its name, its role, the tank it draws from and its [`LineResistance`][machwave.models.feed_systems.lines.LineResistance] — and the [`LineState`][machwave.models.feed_systems.lines.LineState] the integrator carries for it. |

## The `FeedSystem` contract

A feed system delivers one [`PropellantLine`][machwave.models.feed_systems.lines.PropellantLine] per propellant, keyed by line name, and every cycle implementation extends [`FeedSystem`][machwave.models.feed_systems.base.FeedSystem] to supply the pressure at the head of every line:

- `get_head_pressures(tank_states) -> dict[str, float]`

From those, the base class assembles the state every line is fed with:

- `get_head_states(tank_states) -> dict[str, FluidState]`

It then solves the flow of every line through its [`Injector`][machwave.models.thrust_chamber.injector.Injector] element together with its line loss:

- `get_line_mass_flows(chamber_pressure, *, injector, head_states) -> dict[str, float]`

A line stops feeding once its injector inlet pressure at zero flow is no more than the chamber pressure:

- `get_zero_flow_inlet_pressures(head_states) -> dict[str, float]`

`get_tank_states(line_states)` resolves every tank once from the [`LineState`][machwave.models.feed_systems.lines.LineState] of every line, what the integrator carries for it, keyed by line name.
`get_head_pressures`, `get_head_states` and `get_propellant_mass_properties` take those tank states.
`get_drained_line_states(line_states, mass_drained, *, time_step)` steps the propellant and pressurant masses once the line flows are known.

The default head state is the tank fluid at the tank temperature and density, at the pressure the cycle delivers to the line, before the line loss.
A cycle that heats or pressurizes a propellant on the way, such as a regenerative jacket or a pump, overrides `get_head_states` to say so.

[`machwave.simulation.biliquid.states.BiliquidEngineState.run_timestep`][machwave.simulation.biliquid.states.BiliquidEngineState.run_timestep] reads every head state once per integration step, then asks whether every line can still feed and for the line flows at each chamber pressure the solver tries.

## Public surface

Importing from `machwave.models.feed_systems` exposes the abstract base, every concrete cycle, and the `components` sub-package:

```python
from machwave.models.feed_systems import (
    FeedSystem,
    StackedTankPressureFedFeedSystem,
    components,
)

pump_spec = components.PumpSpec(
    name="oxidizer pump",
    isentropic_efficiency=0.7,
    pressure_rise=5.0e6,
    volumetric_flow_design=2.0e-3,
    shaft_speed_design=3000.0,
)
```

The top-level `machwave` package additionally re-exports `feed_systems` as a shortcut, so `from machwave import feed_systems` and `feed_systems.StackedTankPressureFedFeedSystem` work identically.

::: machwave.models.feed_systems

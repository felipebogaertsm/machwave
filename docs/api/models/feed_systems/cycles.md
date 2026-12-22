# models.feed_systems.cycles

Concrete feed-system cycle implementations. A *cycle* is the topology that determines how propellant is pressurised on its way from the tanks to the injector — pressure stored in the tanks themselves, electrically driven pumps, turbine-driven pumps powered by a small bleed-off combustor, and so on. Each module in this sub-package implements one topology and conforms to the [`FeedSystem`][machwave.models.feed_systems.base.FeedSystem] contract so the simulation loop can treat them interchangeably.

## Available cycles

- [`StackedTankPressureFedFeedSystem`](#stackedtankpressurefedfeedsystem) — Pressure-fed engine with the oxidizer tank stacked directly above a piston-separated fuel tank. Tank pressure provides both propellants' driving head.
- [`PressureFedFeedSystem`](#pressurefedfeedsystem) — Pressure-fed engine whose lines each run on the pressure of their own tank, self-pressurized or regulated.
- [`SingleLinePressureFedFeedSystem`](#singlelinepressurefedfeedsystem) — Pressure-fed engine feeding one line, which the tank pressurizes itself. The one-line case of the contract: an oxidizer-only hybrid feed or a monoliquid.

The cycle reads tank state through the [`PropellantLine`][machwave.models.feed_systems.lines.PropellantLine] instances it was constructed with, and combines that state with any [component specs](components.md) it owns to say what reaches the injector face.
The simulation step lives in [`BiliquidEngineState.run_timestep`][machwave.simulation.biliquid.states.BiliquidEngineState.run_timestep], which calls `get_head_states` once per integration step and `get_line_mass_flows` at each chamber pressure the solver tries.

---

## `StackedTankPressureFedFeedSystem`

A pressure-fed engine whose propellant tanks are arranged as a single vertical stack separated by a piston.
The tank at the top of the stack, `pressurizing_line`, pressurizes every propellant.
It pressurizes its own line directly and every line below it through the piston.
The piston loses `piston_loss`.
Each line loses what its [`LineResistance`][machwave.models.feed_systems.lines.LineResistance] takes at the line flow.

**Construction**

The two-line case a biliquid engine runs on has a convenience constructor, which names the lines `"oxidizer"` and `"fuel"`:

```python
from machwave.models.feed_systems import (
    FixedPressureDrop,
    QuadraticLoss,
    StackedTankPressureFedFeedSystem,
)
from machwave.models.feed_systems.tank import Tank

feed_system = StackedTankPressureFedFeedSystem.from_oxidizer_and_fuel(
    oxidizer_tank=Tank("N2O", volume=0.010, temperature=298.0, initial_fluid_mass=5.0),
    fuel_tank=Tank(
        "Ethanol", volume=0.008, temperature=298.0, initial_fluid_mass=3.0,
        isothermal=True,
    ),
    piston_loss=0.0,  # Pa
    oxidizer_line_resistance=QuadraticLoss.from_design_point(
        pressure_drop=2e5, mass_flow=0.83, density=725.0, flow_area=9.37e-5
    ),
    fuel_line_resistance=FixedPressureDrop(pressure_drop=2e5),
)
```

Any other propellant count is built from the lines themselves — here a triliquid with a diluent below the piston:

```python
from machwave.models.feed_systems import PropellantLine, StackedTankPressureFedFeedSystem
from machwave.models.propellants import ComponentRole

feed_system = StackedTankPressureFedFeedSystem(
    lines=[
        PropellantLine(
            name="oxidizer",
            role=ComponentRole.OXIDIZER,
            tank=oxidizer_tank,
            resistance=oxidizer_resistance,
        ),
        PropellantLine(
            name="fuel",
            role=ComponentRole.FUEL,
            tank=fuel_tank,
            resistance=fuel_resistance,
        ),
        PropellantLine(name="diluent", role=ComponentRole.ADDITIVE, tank=diluent_tank),
    ],
    pressurizing_line="oxidizer",
    piston_loss=1e5,
)
```

**Mass-flow model.** The feed system supplies the head state of every line and the injector does the orifice dispatch.
Head pressure is the pressurizing tank pressure for its own line and that pressure less `piston_loss` for every line below the piston.
The injector inlet pressure is the head pressure less the line loss at the line flow.
Downstream pressure is `chamber_pressure`.
Head density comes from [`Tank.get_density`][machwave.models.feed_systems.tank.Tank.get_density].

The line loss is a [`FixedPressureDrop`][machwave.models.feed_systems.lines.FixedPressureDrop], the same at every flow, or a [`QuadraticLoss`][machwave.models.feed_systems.lines.QuadraticLoss], which grows with the square of the line flow.
A line given no loss model takes a zero fixed pressure drop.

---

## `PressureFedFeedSystem`

Any number of propellant lines, each on the pressure of its own tank.
Each tank is a self-pressurized [`Tank`][machwave.models.feed_systems.tank.Tank] or a [`RegulatedTank`][machwave.models.feed_systems.regulated_tank.RegulatedTank].

**Construction**

```python
from machwave.models.feed_systems import PressureFedFeedSystem, PropellantLine
from machwave.models.feed_systems.pressurant import PressurantBottle
from machwave.models.feed_systems.regulated_tank import (
    IdealPressureRegulator,
    RegulatedTank,
)
from machwave.models.feed_systems.tank import Tank
from machwave.models.propellants import ComponentRole

feed_system = PressureFedFeedSystem(
    lines=[
        PropellantLine(
            name="oxidizer",
            role=ComponentRole.OXIDIZER,
            tank=Tank("N2O", volume=0.010, temperature=298.0, initial_fluid_mass=5.0),
        ),
        PropellantLine(
            name="fuel",
            role=ComponentRole.FUEL,
            tank=RegulatedTank(
                "Ethanol",
                volume=0.008,
                temperature=298.0,
                initial_fluid_mass=3.0,
                regulator=IdealPressureRegulator(
                    setpoint_pressure=5.0e6,  # Pa
                    supply=PressurantBottle(
                        pressurant_name="Nitrogen",
                        volume=0.004,  # m^3
                        initial_pressure=30.0e6,  # Pa
                        initial_temperature=293.15,  # K
                    ),
                ),
            ),
        ),
    ],
)
```

---

## `SingleLinePressureFedFeedSystem`

One propellant line, pressurized by its own tank.
A self-pressurized propellant rides its vapor pressure while liquid remains, then blows down on the real-gas equation of state.
What reaches the injector is that pressure less the line loss at the line flow.
An empty tank delivers nothing, which stops the flow at the injector element.

**Construction**

```python
from machwave.models.feed_systems import (
    QuadraticLoss,
    SingleLinePressureFedFeedSystem,
)
from machwave.models.feed_systems.tank import Tank

feed_system = SingleLinePressureFedFeedSystem.from_oxidizer_tank(
    oxidizer_tank=Tank("N2O", volume=0.010, temperature=298.0, initial_fluid_mass=5.0),
    line_resistance=QuadraticLoss(loss_coefficient=8.0, flow_area=9.37e-5),
)
```

A monoliquid names its own line and role instead, through the `PropellantLine` constructor.

---

::: machwave.models.feed_systems.cycles

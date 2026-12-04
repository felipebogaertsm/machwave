# Feed Systems

The feed system in a liquid or hybrid rocket engine delivers propellants from their storage tanks to the injector.
Machwave models it as a set of propellant lines, one per propellant.
The feed system therefore does not depend on the number of propellants, and the same architecture serves hybrid, monoliquid, biliquid and triliquid engines.

## Propellant Lines

A propellant line has four attributes:

1. **Name**: identifies the line across the whole simulation.
2. **Role**: the part the propellant plays in the mixture (oxidizer, fuel or additive).
3. **Tank**: the tank the line drains from.
4. **Resistance**: the hydraulic resistance of the feedline from the tank to the injector, or none.

The feed system holds its lines keyed by name and works on all of them at once: it receives the state of every line and returns a result for every line.
A cycle is defined by how it pressurizes its lines, whatever their number.

The names join the models together.
The injector holds one element per line name, and the simulation records mass, mass flow rate, tank pressure and tank temperature per line name.
A line added to the feed system appears at the injector face and in the results without any of them depending on an order.

The roles are what the physics reads.
Flows are summed by role, so the mixture ratio keeps its meaning at any propellant count, and an additive line flows without entering it.

## The Injector Face

The feed system owns everything upstream of the injector face: tank state, feedline pressure drop and the piston in a stacked-tank cycle.
The injector owns the orifice.

What passes between them is the fluid state at the face: fluid name, pressure, temperature and density.
That is the whole interface, so the injector never sees a tank.

```mermaid
flowchart LR
    TANK["Tank"] -->|"pressure, temperature, density"| PISTON["piston loss"]
    PISTON -->|"fluid state at the feedline head"| LINE["feedline loss"]
    LINE -->|"fluid state at the face"| EL["Injector element"]
    EL -->|"mass flow, kg/s"| CH["Combustion chamber"]
```

## Solving Every Line Together

The feed system takes the state of every line and returns the state at the head of every feedline in a single call.

The lines are solved together because they can be coupled.
In a stacked-tank cycle the fuel is pressurized by the oxidizer ullage through a piston, so the fuel inlet pressure depends on the oxidizer state.

The state each line contributes is its fluid mass and, for a tank running an energy balance, its internal energy.
These are the variables the integrator carries between timesteps.

## Pressure-Fed Cycles

### Stacked Tanks

In a stacked-tank cycle the tanks sit in a vertical stack.
The tank at the top, the **pressurizing line**, sets the pressure of the whole system and drives every tank below it through a piston.

For the pressurizing line $p$ and for any other line $i$:

$$
P_{\text{head},p} = P_{\text{tank},p}, \qquad
P_{\text{head},i} = P_{\text{tank},p} - \Delta P_{\text{piston}}
$$

where:

- $P_{\text{head},i}$ is the pressure at the head of the line's feedline [Pa]
- $P_{\text{tank},p}$ is the pressure of the pressurizing line's tank [Pa]
- $\Delta P_{\text{piston}}$ is the pressure loss across the piston [Pa], taken by every line below the top of the stack

The piston loss is a fixed input, the same at every flow.

### Single Line

The single-line cycle is the one-line case:

$$
P_\text{head} = P_\text{tank}
$$

The tank pressurizes itself.
A self-pressurized propellant such as nitrous oxide is driven by its own vapor pressure while liquid remains, then blows down on the real-gas equation of state once the liquid is gone.
An empty tank has zero pressure, which stops the flow at the injector element.

This is the arrangement of an oxidizer-only hybrid feed and of a monoliquid engine.

## Feedline Loss

The injector element sees the feedline head pressure less the feedline loss:

$$
P_\text{inlet} = P_\text{head} - \Delta P_\text{line}
$$

where:

- $P_\text{inlet}$ is the pressure at the injector inlet [Pa]
- $\Delta P_\text{line}$ is the pressure loss along the feedline [Pa]

Each line takes one of two loss models, or none:

| Model | $\Delta P_\text{line}$ | Inputs | Holds |
| --- | --- | --- | --- |
| Fixed pressure drop | Constant | $\Delta P_\text{line}$ | At the design flow only |
| Loss coefficient method (Idelchik, Ch. 1) | $K\, \dot{m}^2 / (2 \rho A^2)$ | $K$, $A$ | At any flow, for incompressible, fully turbulent flow |

where:

- $K$ is the loss coefficient, which lumps the friction and fitting losses [-]
- $\dot{m}$ is the line mass flow [kg/s]
- $\rho$ is the fluid density at the feedline head [kg/m³]
- $A$ is the flow area $K$ is referred to [m²]

A fixed drop stops the flow once the head is less than $\Delta P_\text{line}$ above the chamber pressure.
The loss coefficient method keeps the line flowing down to any positive difference, because its loss vanishes with the flow.
Its loss depends on the flow the injector element passes, so the two are solved together, as the coupling below describes.
A line with no resistance loses nothing.

## The Orifice

An injector element is a discharge coefficient, a flow area and a mass flow model.
It depends only on its own inlet state and the chamber pressure, and delivers no flow once the chamber pressure reaches the inlet pressure (backflow is not modeled).

The **single-phase incompressible** (SPI) orifice equation applies to a subcooled liquid:

$$
\dot{m} = C_d\, A\, \sqrt{2 \rho \left(P_\text{inlet} - P_0\right)}
$$

The **homogeneous equilibrium model** (HEM) applies to a self-pressurized propellant whose liquid flashes across the orifice and can choke at the two-phase speed of sound:

$$
\dot{m} = C_d\, A\, G_\text{HEM}
$$

where:

- $C_d$ is the discharge coefficient [-]
- $A$ is the orifice flow area [m²]
- $\rho$ is the liquid density at the inlet [kg/m³]
- $P_0$ is the chamber pressure [Pa]
- $G_\text{HEM}$ is the homogeneous equilibrium mass flux [kg/(m²·s)]

The mass flux is found by expanding the inlet fluid isentropically to a pressure $P$ between the chamber and the inlet, with the liquid and vapor in equilibrium at every point:

$$
G(P) = \rho(P)\, \sqrt{2 \left(h_\text{inlet} - h(P)\right)}, \qquad G_\text{HEM} = \max_{P_0 \le P \le P_\text{inlet}} G(P)
$$

The orifice is choked when the maximum lies above the chamber pressure, and then the flow no longer responds to $P_0$.

## Coupling with the Chamber

Each timestep, the feedline head state of every line is read once.
At each chamber pressure the Runge–Kutta solver tries, the flow of every line with a resistance is solved together with its injector element:

- The element sees the head pressure less the feedline loss at the same flow.
- A bracketed root find takes the flow between zero and the flow with no feedline loss.
- An element that passes no less flow at the lower inlet pressure keeps the flow with no feedline loss.
  The homogeneous equilibrium model does this from a saturated inlet.

No line can deliver more than the mass it has left over the timestep.

```mermaid
flowchart LR
    STATE["Engine state"] -->|"line states"| FEED["Feed system"]
    FEED -->|"feedline head states"| INJ["Injector and feedline losses"]
    INJ -->|"mass flow per line, kg/s"| STATE
    STATE -->|"chamber pressure, O/F"| PROP["Propellant"]
    PROP -->|"thermochemical properties"| STATE
```

The **mixture ratio** (O/F) is the total oxidizer flow over the total fuel flow, summed by line role:

$$
\text{O/F} = \frac{\sum_{i \in \text{oxidizer}} \dot{m}_i}{\sum_{j \in \text{fuel}} \dot{m}_j}
$$

An additive line is not part of either sum.
A monoliquid has no oxidizer flow and therefore no mixture ratio, so its propellant is evaluated at its own formulation.

A tank running an **energy balance** carries its internal energy as a second state variable.
Draining removes the enthalpy of the fluid that left:

$$
U_{n+1} = U_n - \Delta m\, h_\text{out}
$$

The remaining liquid boils to refill the ullage and cools as it does, so the saturation pressure drops over the burn.
An isothermal tank holds it constant while liquid remains.

## Propellant Count

| Lines | Engine | Cycle |
| --- | --- | --- |
| 1 | Hybrid motor (oxidizer only), monoliquid engine | Single line |
| 2 | Biliquid engine | Stacked tanks |
| 3 | Triliquid engine, with a diluent or coolant line | Stacked tanks |

The feed system, the injector and the recorded results work at every count.
The thermochemistry of a three-propellant mixture is a separate problem: the equilibrium calculation takes one oxidizer and one fuel, so a third stream has to be blended into one of them before it can be evaluated.

## Implementation

A line is a [`PropellantLine`][machwave.models.feed_systems.lines.PropellantLine], with its role given by [`ComponentRole`][machwave.models.propellants.components.ComponentRole], its tank by [`Tank`][machwave.models.feed_systems.tank.Tank] and its feedline loss by a [`FeedlineResistance`][machwave.models.feed_systems.lines.FeedlineResistance]: [`FixedPressureDrop`][machwave.models.feed_systems.lines.FixedPressureDrop] or [`QuadraticLoss`][machwave.models.feed_systems.lines.QuadraticLoss].
The state each line contributes per timestep is a [`LineState`][machwave.models.feed_systems.lines.LineState], and the state at the injector face is a [`FluidState`][machwave.common.fluid_state.FluidState].

Every cycle derives from [`FeedSystem`][machwave.models.feed_systems.base.FeedSystem].
[`get_inlet_states`][machwave.models.feed_systems.base.FeedSystem.get_inlet_states] solves every line in one call; a concrete cycle implements only [`get_inlet_pressures`][machwave.models.feed_systems.base.FeedSystem.get_inlet_pressures], and the base class builds the fluid states from the tanks.
The two cycles are [`StackedTankPressureFedFeedSystem`][machwave.models.feed_systems.cycles.StackedTankPressureFedFeedSystem] and [`SingleLinePressureFedFeedSystem`][machwave.models.feed_systems.cycles.SingleLinePressureFedFeedSystem].
Self-pressurization, blowdown and the energy balance are handled by [`Tank.get_pressure`][machwave.models.feed_systems.tank.Tank.get_pressure].

The orifice is an [`InjectorElement`][machwave.models.thrust_chamber.injector.InjectorElement], and an [`Injector`][machwave.models.thrust_chamber.injector.Injector] holds one element per line name.
[`get_mass_flows`][machwave.models.thrust_chamber.injector.Injector.get_mass_flows] returns the flow of every line at a given chamber pressure.

The coupling with the chamber, including the solve of each line flow with its feedline loss, happens in [`BiliquidEngineState.run_timestep`][machwave.simulation.biliquid.states.BiliquidEngineState.run_timestep].

# References

1. Sutton, G. P., & Biblarz, O. (2017). *Rocket Propulsion Elements* (9th ed.). Wiley. Sections 6.3 and 10.2.
2. Whitmore, S. A., & Chandler, S. N. (2010). Engineering model for self-pressurizing saturated-N2O-propellant feed systems. *Journal of Propulsion and Power*, 26(4), 706-714.
3. Idelchik, I. E. (1996). *Handbook of Hydraulic Resistance* (3rd ed.). Begell House. Chapter 1.

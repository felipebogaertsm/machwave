# Feed Systems

The feed system in a liquid or hybrid rocket engine delivers propellants from their storage tanks to the injector.
Machwave models it as a set of propellant lines, one per propellant.
The feed system therefore does not depend on the number of propellants, and the same architecture serves hybrid, monoliquid, biliquid and triliquid engines.

## Propellant Lines

A propellant line has four attributes, and a fifth if it cools the chamber:

1. **Name**: identifies the line across the whole simulation.
2. **Role**: the part the propellant plays in the mixture (oxidizer, fuel or additive).
3. **Tank**: the tank the line drains from.
4. **Resistance**: the hydraulic resistance of the line from the tank to the injector.
5. **Jacket**: the regenerative cooling jacket between the line loss and the injector.

The feed system holds its lines keyed by name and works on all of them at once: it receives the state of every line and returns a result for every line.
A cycle is defined by how it pressurizes its lines, whatever their number.

The names join the models together.
The injector holds one element per line name, and the simulation records mass, mass flow rate, tank pressure and tank temperature per line name.
A line added to the feed system appears at the injector face and in the results without any of them depending on an order.

The roles are what the physics reads.
Flows are summed by role, so the mixture ratio keeps its meaning at any propellant count, and an additive line flows without entering it.

## The Injector Face

The feed system owns everything upstream of the injector face: tank state, line pressure drop, cooling jacket and the piston in a stacked-tank cycle.
The injector owns the orifice.

What passes between them is the fluid state at the face: fluid name, pressure, temperature and density.
That is the whole interface, so the injector never sees a tank.

```mermaid
flowchart LR
    TANK["Tank"] -->|"pressure, temperature, density"| PISTON["piston loss"]
    PISTON -->|"fluid state at the line head"| LINE["line loss"]
    LINE -->|"fluid state at the jacket inlet"| JACKET["cooling jacket"]
    JACKET -->|"fluid state at the face"| EL["Injector element"]
    EL -->|"mass flow, kg/s"| CH["Combustion chamber"]
```

## Solving Every Line Together

The feed system takes the state of every line and returns the state at the head of every line in a single call.

The lines are solved together because they can be coupled.
In a stacked-tank cycle the fuel is pressurized by the oxidizer ullage through a piston, so the fuel head pressure depends on the oxidizer state.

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

- $P_{\text{head},i}$ is the pressure at the head of the line [Pa]
- $P_{\text{tank},p}$ is the pressure of the pressurizing line's tank [Pa]
- $\Delta P_{\text{piston}}$ is the pressure loss across the piston [Pa], taken by every line below the top of the stack

The piston loss is a fixed input, the same at every flow.

### Separate Tanks

Each line runs on the pressure of its own tank:

$$
P_{\text{head},i} = P_{\text{tank},i}
$$

The single-line cycle is the one-line case.
It is the arrangement of an oxidizer-only hybrid feed and of a monoliquid engine.

A tank is either self-pressurized or regulated.
A self-pressurized propellant such as nitrous oxide is driven by its own vapor pressure while liquid remains, then blows down on the real-gas equation of state once the liquid is gone.
An empty self-pressurized tank has zero pressure, which stops the flow at the injector element.

### Regulated Tanks

A subcooled propellant has too little vapor pressure to feed the engine.
A regulator then holds the ullage at a setpoint above the vapor pressure with stored inert gas, the pressurant.
The pressurant fills the volume the liquid leaves (NASA SP-8112):

$$
\dot m_g = \dot m_l \frac{\rho_g}{\rho_l}
$$

where:

- $\dot m_g$ is the pressurant mass flow into the ullage [kg/s]
- $\dot m_l$ is the liquid mass flow out of the tank [kg/s]
- $\rho_g$ is the pressurant density as it leaves the regulator [kg/m$^3$]
- $\rho_l$ is the liquid density at the setpoint pressure and loading temperature [kg/m$^3$]

This holds at a constant ullage pressure.
The model assumes that:

- The lines between the supply and the ullage lose no pressure.
- The propellant stays at its loading temperature and its density at the setpoint, and does not evaporate into the ullage.

The supply is either unlimited, which delivers gas at a fixed temperature, or a pressurant tank.

The simulation records the pressurant delivered to each tank.
The gas in the ullage before the burn is not counted, and the pressurant does not enter the propellant mass, center of gravity or inertia.

### Regulator

An ideal regulator holds its setpoint at any flow and any supply pressure.
The outlet pressure of a real one falls as the flow rises, which is the droop, and rises as the supply pressure falls.
The model takes both effects as linear, so the coefficients hold only over the range they were fitted to:

$$
p_\text{reg} = p_\text{set} - k_q \dot m_g + k_s \left( p_{\text{supply},0} - p_\text{supply} \right)
$$

where:

- $p_\text{reg}$ is the regulated outlet pressure [Pa]
- $p_\text{set}$ is the setpoint pressure, at zero flow and the initial supply pressure [Pa]
- $k_q$ is the droop coefficient [Pa s/kg]
- $\dot m_g$ is the pressurant mass flow through the regulator [kg/s]
- $k_s$ is the supply pressure coefficient [-]
- $p_\text{supply}$ is the supply pressure, and $p_{\text{supply},0}$ its value as loaded [Pa]

With both coefficients at zero the regulator is ideal.
An unlimited supply never loses pressure, so only the droop acts on it.

The gas from a pressurant tank expands across the regulator at constant enthalpy, because it exchanges no heat or work there (Cengel & Boles, Chapter 5):

$$
h(T_\text{supply}, p_\text{supply}) = h(T_g, P_\text{tank})
$$

where:

- $h$ is the specific enthalpy [J/kg]
- $T_\text{supply}$ and $p_\text{supply}$ are the temperature [K] and pressure [Pa] in the pressurant tank
- $T_g$ is the temperature of the gas as it reaches the ullage [K]
- $P_\text{tank}$ is the propellant tank pressure [Pa]

A real gas changes temperature in this expansion, which is the Joule-Thomson effect.
Nitrogen from 300 bar and 293 K reaches 30 bar at 262 K, so the ullage takes 13% more gas than at the supply temperature.
Helium warms to 310 K instead.

### Pressurant Tank

A pressurant tank, also called a pressurant bottle, stores the inert gas at high pressure.
It holds no propellant, and is separate from the propellant tanks it pressurizes.
It loses pressure and temperature as it empties.
The gas left in it expands at constant entropy (Cengel & Boles, Chapter 7), because the burn is too short for much heat to cross the wall:

$$
\rho_\text{supply} = \frac{m_{\text{supply},0} - m_g}{V_\text{supply}}, \qquad
s(\rho_\text{supply}, p_\text{supply}) = s_{\text{supply},0}
$$

where:

- $\rho_\text{supply}$ is the density of the gas in the pressurant tank [kg/m$^3$]
- $m_{\text{supply},0}$ is the gas mass loaded in the pressurant tank [kg]
- $m_g$ is the gas mass delivered to every propellant tank it feeds [kg]
- $V_\text{supply}$ is the pressurant tank volume [m$^3$]
- $p_\text{supply}$ is the pressurant tank pressure [Pa]
- $s$ is the specific entropy, and $s_{\text{supply},0}$ its value as loaded [J/(kg K)]

Regulation ends once the pressurant tank pressure falls to the regulated pressure.
The regulator is then fully open, and the propellant tank pressure falls with the pressurant tank:

$$
P_\text{tank} = \min(p_\text{reg}, p_\text{supply})
$$

where:

- $P_\text{tank}$ is the propellant tank pressure [Pa]
- $p_\text{reg}$ is the regulated outlet pressure [Pa]

As the propellant tank pressure changes, the gas already in the ullage expands or is compressed at constant entropy.
The pressurant tank fills only the volume that gas leaves empty:

$$
\Delta m_g = \rho_g \left( V_u + \Delta V_l - \frac{m_u}{\rho_u + \Delta P_\text{tank} / a_u^2} \right)
$$

where:

- $\Delta m_g$ is the gas mass delivered to the propellant tank over the step [kg]
- $V_u$ is the ullage volume at the start of the step [m$^3$]
- $\Delta V_l$ is the volume the liquid leaves over the step [m$^3$]
- $m_u$ and $\rho_u$ are the mass [kg] and density [kg/m$^3$] of the ullage gas at the start of the step
- $\Delta P_\text{tank}$ is the change of the propellant tank pressure over the step [Pa]
- $a_u$ is the speed of sound in the ullage gas, which gives the density change at constant entropy (Cengel & Boles, Chapter 17) [m/s]

While the propellant tank pressure does not change, the equation reduces to the one of the regulated tank above.
The droop makes the propellant tank pressure depend on the gas flow $\Delta m_g / \Delta t$ over the step, and the gas flow depends on that pressure, so each step solves both together.
The gas delivered over a step sets the state of the pressurant tank, and that state sets how much gas the propellant tanks take, so the two are solved together.
Propellant tanks that share a pressurant tank are solved in the same step, each at its own setpoint.

No gas flows back into the pressurant tank.
A propellant tank that drains slowly while another empties the pressurant tank therefore stays above its pressure, and its ullage expands on its own.

The model stops with an error in three cases:

- The propellant tank pressure falls to the saturation pressure of the propellant, which would start to boil.
- The gas in the pressurant tank starts to condense.
- The gas condenses as it expands across the regulator.

## Line Loss

The injector element sees the line head pressure less the line loss:

$$
P_\text{inlet} = P_\text{head} - \Delta P_\text{line}
$$

where:

- $P_\text{inlet}$ is the pressure at the injector inlet [Pa]
- $\Delta P_\text{line}$ is the pressure loss along the line [Pa]

Each line takes one of two loss models:

| Model | $\Delta P_\text{line}$ | Inputs |
| --- | --- | --- |
| Fixed pressure drop | Constant | $\Delta P_\text{line}$ |
| Loss coefficient method (Idelchik, Chapter 1) | $K\, \dot{m}^2 / (2 \rho A^2)$ | $K$, $A$ |

where:

- $K$ is the loss coefficient, which lumps the friction and fitting losses [-]
- $\dot{m}$ is the line mass flow [kg/s]
- $\rho$ is the fluid density at the line head [kg/m³]
- $A$ is the flow area $K$ is referred to [m²]

The loss coefficient method keeps the line flowing down to any positive difference between the head and the chamber pressure, because its loss vanishes with the flow.
Its loss depends on the flow the injector element passes, so the two are solved together, as the coupling below describes.
A line given no loss model takes a zero fixed pressure drop.

## Regenerative Jacket

A regeneratively cooled engine sends one propellant, the coolant, through channels in the chamber and nozzle walls before the injector.
The coolant loses pressure in the channels and heats up, which matters to the engine in two ways.
A hotter liquid is less dense, so the injector passes less of it and the mixture ratio shifts.
The heat it absorbs also returns to the chamber, which raises the flame temperature.

The heat transfer calculation is done outside Machwave, which takes its result as a pressure drop and a temperature rise.
The state at the injector inlet is then:

$$
P_\text{inlet} = P_\text{head} - \Delta P_\text{line} - \Delta P_\text{jacket}, \qquad
T_\text{inlet} = T_\text{head} + \Delta T_\text{jacket}
$$

where:

- $P_\text{inlet}$ is the pressure at the injector inlet [Pa]
- $P_\text{head}$ is the pressure at the line head [Pa]
- $\Delta P_\text{line}$ is the line pressure drop [Pa]
- $\Delta P_\text{jacket}$ is the pressure drop across the jacket [Pa]
- $T_\text{inlet}$ is the temperature at the injector inlet [K]
- $T_\text{head}$ is the temperature at the line head [K]
- $\Delta T_\text{jacket}$ is the coolant temperature rise across the jacket [K]

The density at the injector inlet follows from that pressure and temperature.
The heat pickup is a result, because an energy balance on the coolant sets it (Cengel & Boles, Section 5-3):

$$
\dot Q = \dot m \left[ h(T_\text{inlet}, P_\text{inlet}) - h(T_\text{head}, P_\text{head} - \Delta P_\text{line}) \right]
$$

where:

- $\dot Q$ is the heat pickup [W]
- $\dot m$ is the coolant mass flow [kg/s]
- $h$ is the specific enthalpy of the coolant [J/kg]
- $T_\text{inlet}$ and $P_\text{inlet}$ are the temperature [K] and pressure [Pa] at the injector inlet
- $T_\text{head}$ and $P_\text{head}$ are the temperature [K] and pressure [Pa] at the line head
- $\Delta P_\text{line}$ is the line pressure drop [Pa]

The equilibrium calculation adds the enthalpy gain $\dot Q / \dot m$ to the enthalpy of the propellant component.
The heat an additive line absorbs is recorded but not added, because the equilibrium calculation leaves additives out.
Once the feed stops there is no coolant flow and no gain, so the propellant is evaluated at its tank enthalpy.

The model assumes that:

- The pressure drop and the temperature rise hold at every flow, so they are less accurate away from the design point.
- The combustion gas keeps the heat it loses to the wall, so the simulated flame temperature is an upper bound.

The simulation stops with an error if the coolant leaves the jacket at or above its saturation temperature, because it would boil in the channels.
A coolant above its critical pressure has no saturation temperature and is exempt.
A tank whose pressure falls during the burn can therefore reach this limit before it empties.

## The Orifice

An injector element is a discharge coefficient, a flow area and a non-equilibrium factor.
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

Every element blends the two by Dyer's non-homogeneous non-equilibrium model (Dyer et al. 2007, Eqs. 35 to 37):

$$
\dot{m} = \frac{\kappa}{1 + \kappa}\, \dot{m}_\text{SPI} + \frac{1}{1 + \kappa}\, \dot{m}_\text{HEM}, \qquad \kappa = f \sqrt{\frac{P_\text{inlet} - P_0}{P_v - P_0}}
$$

where:

- $\dot{m}_\text{SPI}$ and $\dot{m}_\text{HEM}$ are the two flows above [kg/s]
- $P_v$ is the vapor pressure at the inlet temperature [Pa]
- $f$ is the non-equilibrium factor of the element [-]

A liquid whose vapor pressure is at or below the chamber pressure takes the SPI flow.
The factor calibrates the element against cold-flow data, next to the discharge coefficient.
An infinite factor gives the SPI flow without any CoolProp call.

## Coupling with the Chamber

Each timestep, the line head state of every line is read once.
At each chamber pressure the Runge–Kutta solver tries, the flow of every line satisfies:

$$
\dot m = \dot m_\text{element}\left(P_\text{head} - \Delta P_\text{line}(\dot m) - \Delta P_\text{jacket},\, P_c\right)
$$

where:

- $\dot m$ is the line mass flow [kg/s]
- $\dot m_\text{element}$ is the flow the injector element passes from a given inlet pressure into the chamber [kg/s]
- $\Delta P_\text{jacket}$ is zero on a line without a jacket [Pa]
- $P_c$ is the chamber pressure [Pa]

The model has these consequences:

- A line stops feeding once $P_\text{head} - \Delta P_\text{line}(0) - \Delta P_\text{jacket} \le P_c$.
- An element whose flow does not fall with its inlet pressure keeps its lossless flow.

No line can deliver more than the mass it has left over the timestep.
A line draws liquid only while its tank holds the liquid for the whole timestep.
Once the liquid left is less than one timestep's liquid flow, the line draws the tank's vapor, at the saturated vapor density.

```mermaid
flowchart LR
    STATE["Engine state"] -->|"line states"| FEED["Feed system"]
    FEED -->|"line head states"| INJ["Injector and line losses"]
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
| 2 | Biliquid engine | Stacked tanks, separate tanks |
| 3 | Triliquid engine, with a diluent or coolant line | Stacked tanks, separate tanks |

The feed system, the injector and the recorded results work at every count.
The thermochemistry of a three-propellant mixture is a separate problem: the equilibrium calculation takes one oxidizer and one fuel, so a third stream has to be blended into one of them before it can be evaluated.

## Propellant Mass Properties

A placement gives a bore inner diameter and the axial distance from the nozzle exit to the aft end of the bore.
With a placement, the biliquid simulation records the propellant center of gravity and inertia, as the solid simulation does for the grain.
Where the propellant sits depends on the cycle:

- With separate tanks, each line places its own tank. The fluid fills it from the aft end, over the tank volume divided by the bore area.
- A stacked system places the whole stack as one bore. Each line below the piston is a liquid column stacked from the aft end. The piston sits ahead of them, and the top of the stack fills the bore from the piston forward, over its tank volume plus the volume the piston has swept.

The propellant in each volume is modeled with two assumptions:

- Under axial acceleration the liquid settles at the aft end of its volume, on the piston for the top of a stack, and the vapor fills the ullage ahead of it.
- Each phase is a uniform solid cylinder spanning the bore.

The moments of inertia of each phase are then:

$$
I_{xx} = \frac{m r^2}{2}, \qquad I_{yy} = I_{zz} = m \left( \frac{r^2}{4} + \frac{L^2}{12} \right)
$$

(Meriam & Kraige, Table D/4)

where:

- $I_{xx}$ is the moment of inertia about the engine axis [kg m$^2$]
- $I_{yy}$ and $I_{zz}$ are the transverse moments of inertia [kg m$^2$]
- $m$ is the mass of the phase [kg]
- $r$ is the tank inner radius [m]
- $L$ is the length the phase fills [m]

The parallel axis theorem combines the phases and then the tanks (Meriam & Kraige, Appendix B).
Placements do not change the internal ballistics.

## Implementation

A line is a [`PropellantLine`][machwave.models.feed_systems.lines.PropellantLine], with its role given by [`ComponentRole`][machwave.models.propellants.components.ComponentRole], its tank by a [`PropellantTank`][machwave.models.feed_systems.tank.PropellantTank] and its line loss by a [`LineResistance`][machwave.models.feed_systems.lines.LineResistance].
Its cooling jacket is a [`RegenerativeJacketSpec`][machwave.models.feed_systems.components.RegenerativeJacketSpec].
[`get_injector_inlet_state`][machwave.models.feed_systems.lines.PropellantLine.get_injector_inlet_state] gives the state at the jacket outlet, and [`get_jacket_heat_pickup`][machwave.models.feed_systems.lines.PropellantLine.get_jacket_heat_pickup] gives the heat pickup.
The two loss models are [`FixedPressureDrop`][machwave.models.feed_systems.lines.FixedPressureDrop] and [`QuadraticLoss`][machwave.models.feed_systems.lines.QuadraticLoss].
The state each line contributes per timestep is a [`LineState`][machwave.models.feed_systems.lines.LineState], and the state at the injector face is a [`FluidState`][machwave.common.fluid_state.FluidState].

Every cycle derives from [`FeedSystem`][machwave.models.feed_systems.base.FeedSystem].
[`get_head_states`][machwave.models.feed_systems.base.FeedSystem.get_head_states] builds the head state of every line in one call.
A concrete cycle implements only [`get_head_pressures`][machwave.models.feed_systems.base.FeedSystem.get_head_pressures], and the base class builds the fluid states from the tank states [`get_tank_states`][machwave.models.feed_systems.base.FeedSystem.get_tank_states] resolves.
The cycles are [`StackedTankPressureFedFeedSystem`][machwave.models.feed_systems.cycles.StackedTankPressureFedFeedSystem], [`PressureFedFeedSystem`][machwave.models.feed_systems.cycles.PressureFedFeedSystem] and its one-line case [`SingleLinePressureFedFeedSystem`][machwave.models.feed_systems.cycles.SingleLinePressureFedFeedSystem].
Self-pressurization, blowdown and the energy balance are handled by [`Tank.get_state`][machwave.models.feed_systems.tank.Tank.get_state].
A regulated tank is a [`RegulatedTank`][machwave.models.feed_systems.regulated_tank.RegulatedTank], held by a [`PressureRegulator`][machwave.models.feed_systems.regulated_tank.PressureRegulator].
Its supply is an [`UnlimitedPressurantSupply`][machwave.models.feed_systems.pressurant.UnlimitedPressurantSupply] or a [`PressurantTank`][machwave.models.feed_systems.pressurant.PressurantTank].
[`FeedSystem.get_drained_line_states`][machwave.models.feed_systems.base.FeedSystem.get_drained_line_states] solves the gas delivered over a step.

The orifice is an [`InjectorElement`][machwave.models.thrust_chamber.injector.InjectorElement], and an [`Injector`][machwave.models.thrust_chamber.injector.Injector] holds one element per line name.
[`get_mass_flows`][machwave.models.thrust_chamber.injector.Injector.get_mass_flows] returns the flow of every line at a given chamber pressure.

[`get_line_mass_flows`][machwave.models.feed_systems.base.FeedSystem.get_line_mass_flows] solves the flow of each line with its line loss and jacket.
[`FeedSystemState`][machwave.simulation.feed_system_state.FeedSystemState] steps the tanks and the line flows over the run.
[`BiliquidPropellant.get_heated_propellant`][machwave.models.propellants.BiliquidPropellant.get_heated_propellant] adds the enthalpy gain of the jackets.
The coupling with the chamber happens in [`BiliquidEngineState.run_timestep`][machwave.simulation.biliquid.states.BiliquidEngineState.run_timestep].

A placement is a [`TankPlacement`][machwave.models.feed_systems.lines.TankPlacement], on each line of a system with separate tanks and as `stack_placement` on a stacked system.
[`FeedSystem.get_propellant_mass_properties`][machwave.models.feed_systems.base.FeedSystem.get_propellant_mass_properties] combines the tanks, and [`StackedTankPressureFedFeedSystem.get_propellant_mass_properties`][machwave.models.feed_systems.cycles.StackedTankPressureFedFeedSystem.get_propellant_mass_properties] lays out the stack.

# References

1. Sutton, G. P., & Biblarz, O. (2017). *Rocket Propulsion Elements* (9th ed.). Wiley. Sections 6.3 and 10.2.
2. Whitmore, S. A., & Chandler, S. N. (2010). Engineering model for self-pressurizing saturated-N2O-propellant feed systems. *Journal of Propulsion and Power*, 26(4), 706-714.
3. Dyer, J., Doran, E., Dunn, Z., Lohner, K., Zilliac, G., & Cantwell, B. (2007). Modeling Feed System Flow Physics for Self-Pressurizing Propellants. *AIAA 2007-5702*.
4. Idelchik, I. E. (1996). *Handbook of Hydraulic Resistance* (3rd ed.). Begell House. Chapter 1.
5. NASA SP-8112 (1975). *Pressurization Systems for Liquid Rockets*.
6. Meriam, J. L., & Kraige, L. G. (2012). *Engineering Mechanics: Dynamics* (7th ed.). Wiley. Appendix B and Appendix D, Table D/4.
7. Cengel, Y. A., & Boles, M. A. (2015). *Thermodynamics: An Engineering Approach* (8th ed.). McGraw-Hill. Chapters 5, 7 and 17.

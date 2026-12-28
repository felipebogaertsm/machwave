# Mass Balance

Machwave applies the **conservation of mass** to an open control volume (the combustion chamber).
This means that the rate of change of **mass stored** equals the difference between the **mass inflow** and the **mass outflow**:

$$
\frac{dM_{stored}}{dt} = \dot{m}_{in} - \dot{m}_{out}
$$

(Seidel 1965, Eq. 1)

This principle is applied to all chemical rocket motors/engines modeled in Machwave.
Among the three terms of the equation above, only $\dot{m}_{in}$ depends on the motor/engine category.

By applying the ideal gas law to $M_{stored}$, the mass balance can be rewritten in terms of the chamber stagnation state:

$$
M_{stored} = \rho_c V_0 = \frac{P_0 V_0}{R T_0}
$$

where:
- $\rho_c$ is the chamber gas density [kg/m$^3$]
- $P_0$ is the chamber stagnation pressure [Pa]
- $V_0$ is the free chamber volume [m$^3$]
- $R$ is the specific gas constant of the combustion products [J/(kg-K)]
- $T_0$ is the adiabatic flame temperature [K]

The free chamber volume is the volume of the chamber bore, inside the liner if there is one or the casing if there is none, over the chamber internal length, minus the volume of unburnt propellant.
Inhibitors belong to the grain rather than to the chamber, so an inhibitor sleeve between the grain and the bore wall is not subtracted and the annulus it occupies counts as free chamber volume.

Since the flow in the chamber is assumed quasi-stagnant (low Mach number), the adiabatic flame temperature is taken as the ideal chamber stagnation temperature.

A **characteristic velocity efficiency** $\eta_{c^*}$ accounts for incomplete combustion, heat losses and other losses in the chamber.
It is the ratio of the real to the ideal characteristic velocity:

$$
\eta_{c^*} = \frac{c^*}{c^*_\text{ideal}}, \qquad c^* = \frac{P_0 A_t}{\dot{m}_{out}}, \qquad c^*_\text{ideal} = \frac{\sqrt{R T_0}}{H_\text{choked}}
$$

(Huzel & Huang 1967, Eqs. 1-32 and 1-41; Sutton & Biblarz 2001, Eqs. 2-18 and 3-32)

$A_t = C_d A_{t,\text{geo}}$ is the effective throat area.
$H_\text{choked}$ is the choked flow function defined below.
$c^*_\text{ideal}$ is a property of the combustion products at the chamber conditions.
The ratio $P_0 A_t / \dot{m}_{out}$ equals a characteristic velocity only while the throat is choked, because a subsonic outflow also depends on the external pressure.

Machwave applies $\eta_{c^*}$ to the nozzle outflow, so a choked nozzle delivers $c^* = \eta_{c^*} c^*_\text{ideal}$.
The gas stored in the chamber stays at $T_0$.
The subsonic outflow is divided by $\eta_{c^*}$ as well.
This treats the loss as a loss of energy in the $\sqrt{R T_0}$ term, which both flow regimes share.
It is an assumption, because $\eta_{c^*}$ cannot be measured while the throat is subsonic.

[`get_ideal_characteristic_velocity`][machwave.core.performance.get_ideal_characteristic_velocity] gives $c^*_\text{ideal}$ from $R$, $T_0$ and $k$.
[`ThermochemicalProperties`][machwave.models.propellants.properties.ThermochemicalProperties] exposes it for the chamber products.
The motor derates it by $\eta_{c^*}$.
The mass balance takes its outflow from that same $c^*$.
[`SimulationResult`][machwave.simulation.results.SimulationResult] records `ideal_characteristic_velocity` and `characteristic_velocity` on every step.

Typical values of $\eta_{c^*}$ lie between 0.92 and 0.995 (Sutton & Biblarz 2001, p. 64).
A $c^*$ measured with the geometric throat area already includes the discharge loss.
Machwave models that loss separately through $C_d$.
A unitary $\eta_{c^*}$ overestimates the chamber pressure.

Substituting $M_{stored}$ into the mass balance and rearranging gives the general form of the chamber pressure differential equation:

$$
\frac{dP_0}{dt} = \frac{R T_0}{V_0}\left(\dot{m}_{in} - \dot{m}_{out}\right) - \frac{P_0}{V_0}\frac{dV_0}{dt}
$$

where:

- $P_0$ is the chamber stagnation pressure [Pa]
- $T_0$ is the adiabatic flame temperature [K]
- $V_0$ is the free chamber volume [m$^3$]
- $R$ is the specific gas constant of the combustion products [J/(kg-K)]
- $\dot{m}_{in}$ is the mass inflow rate [kg/s]
- $\dot{m}_{out}$ is the nozzle mass exit rate [kg/s]

In differentiating $M_{stored} = P_0 V_0 / (R T_0)$, the gas constant $R$ and flame temperature $T_0$ are treated as constant in time, so that only $P_0$ and $V_0$ vary; the $dR/dt$ and $dT_0/dt$ contributions are neglected (Seidel 1965).

The mass outflow $\dot{m}_{out}$ is the flow through the nozzle throat and follows the same expression for every motor/engine category.
It is written compactly in terms of a dimensionless flow function $H$:

$$
\dot{m}_{out} = \frac{C_d P_0 A_{t,\text{geo}}}{\eta_{c^*} \sqrt{R T_0}}\, H
$$

where:

- $C_d$ is the throat discharge coefficient (dimensionless)
- $A_{t,\text{geo}}$ is the geometric nozzle throat area [m$^2$]
- $H$ is the dimensionless flow function, set by the throat regime
- $\eta_{c^*}$ is the characteristic velocity efficiency (dimensionless)

$H$ changes depending on the flow condition.
If the flow through the nozzle is **choked**, the sonic condition is reached at the throat and $H = H_{choked}$; if it is **subsonic**, $H = H_{sub}$.
Whether the flow is choked or subsonic is decided by the **critical pressure ratio** $P^*$: writing the back-pressure ratio as $P_r = P_\text{ext} / P_0$, the flow is **choked** when $P_r \leq P^*$ and **subsonic** otherwise.

$$
H_\text{choked} = \sqrt{k}\left(\frac{2}{k+1}\right)^{(k+1)/[2(k-1)]}
$$

$H_\text{choked}$ is the Vandenkerckhove function, often written $\Gamma$.
$H_\text{sub}$ reaches its maximum at $P_r = P^*$, where it equals $H_\text{choked}$, so the outflow is continuous where the nozzle chokes.

$$
H_\text{sub} = \sqrt{\frac{2k}{k-1}}\,P_r^{1/k}\sqrt{1 - P_r^{(k-1)/k}}
$$

(Seidel 1965, Eqs. 19 and 20)

where:

- $k$ is the isentropic exponent of the combustion products, evaluated at chamber conditions — the chamber value, distinct from the exhaust value $k_e$ used for the thrust coefficient in [Thrust and Performance](thrust.md) (dimensionless)
- $P_r = P_\text{ext} / P_0$ is the back-pressure ratio, formed with the external (ambient) pressure $P_\text{ext}$ (dimensionless)
- $P^* = \left(\dfrac{2}{k+1}\right)^{k/(k-1)}$ is the critical pressure ratio (dimensionless)

A choked throat is the normal operating condition.
The subsonic branch matters mainly during ignition and tail-off, when the chamber pressure is close to the ambient pressure.

Substituting $\dot{m}_{out}$ leaves only $\dot{m}_{in}$ to be specified per category, giving the chamber-pressure differential equation for any motor/engine:

$$
\frac{dP_0}{dt} = \frac{R T_0}{V_0}\left(\dot{m}_{in} - \frac{C_d P_0 A_{t,\text{geo}}}{\eta_{c^*} \sqrt{R T_0}}\, H\right) - \frac{P_0}{V_0}\frac{dV_0}{dt}
$$

(Seidel 1965, Eq. 35)

This single differential equation is the foundation of all internal ballistics simulations in Machwave.
It is evaluated by [`compute_chamber_pressure_mass_balance`][machwave.core.mass_balance.compute_chamber_pressure_mass_balance].
The forms of $\dot{m}_{in}$ for each motor/engine category are derived in [Solid Rocket Motor](#solid-rocket-motor), [Biliquid Rocket Engine](#biliquid-rocket-engine) and [Hybrid Rocket Motor](#hybrid-rocket-motor).

## Integrating the Chamber Pressure

The equation is integrated with the classical fourth-order Runge–Kutta (RK4) method.
Both $\dot{m}_{in}$ and $\dot{m}_{out}$ are evaluated at the pressure of each stage.

Near equilibrium, a pressure deviation $\delta$ follows the Dahlquist test equation $\dot{\delta} = \lambda \delta$, with $\lambda = \partial \dot{P}_0 / \partial P_0$ (Dahlquist 1963, Eq. 1.8).
The outflow alone gives $\lambda = -1/t_r$, where $t_r$ is the chamber residence time:

$$
t_r = \frac{\eta_{c^*} V_0}{C_d A_{t,\text{geo}} H \sqrt{R T_0}}
$$

The pressure-dependent inflow shifts $\lambda$ from this value.
The time constant $1/|\lambda|$ is about 0.1 ms in a biliquid engine.
In a solid motor it ranges from below 1 ms at ignition to several milliseconds, growing with the free chamber volume.
When it is shorter than the simulation step, the equation is stiff: stability, rather than accuracy, limits the step.

One RK4 step multiplies $\delta$ by the stability function

$$
G(z) = 1 + z + \frac{z^2}{2} + \frac{z^3}{6} + \frac{z^4}{24}, \qquad z = \lambda \Delta t
$$

(Dahlquist 1963, p. 32)

Its region of absolute stability, $|G(z)| \le 1$, meets the negative real axis at $z \approx -2.785$, the real root of $z^3 + 4z^2 + 12z + 24 = 0$.
Every explicit four-stage, fourth-order Runge–Kutta method shares this function and this limit, because its stability function is a fourth-degree polynomial that matches $e^z$ to fourth order.
The fourth stage of classical RK4 evaluates the balance at $\delta \left(1 + z + z^2/2 + z^3/4\right)$, which changes sign below $z \approx -1.3$.
The stage then sits on the other side of equilibrium, where it can reach a pressure that the burn rate and thermochemistry models do not accept.

The chamber pressure is therefore subcycled: each simulation step takes $N$ equal RK4 substeps, so each substep is at most one time constant, $|z| \le 1$:

$$
N = \max\left(1, \left\lceil -\lambda \Delta t \right\rceil\right)
$$

with $\lambda$ estimated by central difference at the start of the step.
Grain geometry, propellant properties and feed system state change on the time scale of the burn and advance once per simulation step.

Implemented in [`integrate_scalar_ode`][machwave.core.solvers.rk4.integrate_scalar_ode].
[`SimulationResult`][machwave.simulation.results.SimulationResult] records the substep count of each step.

## Solid Rocket Motor

For a solid motor, the mass inflow is generated by the combustion of the solid propellant grain.
The grain burn rate $r$ is dependent on the chamber pressure and is modeled by Saint Robert's law:

$$
r = a P_0^n
$$

(Seidel 1965, Eq. 2)

where:

- $a$ is the burn rate coefficient [m/s/Pa$^n$]
- $n$ is the burn rate exponent (dimensionless)

The mass flow generated is dependent on $r$, the grain density $\rho_p$ (assumed constant per grain segment throughout time) and the instantaneous burn area $A_b$:

$$
\dot{m}_{in} = \rho_p\, r\, A_b
$$

(Seidel 1965, Eq. 3)

where:

- $\rho_p$ is the solid propellant density [kg/m$^3$]
- $r$ is the burn rate [m/s]
- $A_b$ is the instantaneous burn area [m$^2$]

As the propellant regresses, the solid phase recedes and the free chamber volume grows at the volumetric burn rate of the grain:

$$
\dot V_0 = r\, A_b
$$

Implemented in [`SolidMotorState`][machwave.simulation.solid.states.SolidMotorState].

## Biliquid Rocket Engine

For a biliquid engine, the mass inflow is set by the **injector mass flow** of two independent propellant streams.

The total inflow is the sum of the fuel and oxidiser injector streams:

$$
\dot{m}_{in} = \dot{m}_{fuel} + \dot{m}_{ox}
$$

The stream flows $\dot{m}_{fuel}$ and $\dot{m}_{ox}$ are supplied by the feed system implementation. The mass balance consumes only their sum. In addition, a biliquid engine has a rigid chamber ($\dot V_0 = 0$), so the free chamber volume term of the general ODE vanishes.

The chamber state $\{T_0, R, k_{chamber}, k_{exhaust}\}$ is evaluated by NASA-CEA at each step from the current $P_0$, the design expansion ratio, and the instantaneous mixture ratio, as described in [Propellants](propellants.md#mixture-ratio).

Implemented in [`BiliquidEngineState`][machwave.simulation.biliquid.states.BiliquidEngineState].

## Hybrid Rocket Motor

For a hybrid motor, the mass inflow is the sum of the **injector mass flow** of the fluid and the mass that regresses off the port wall:

$$
\dot{m}_{in} = \dot{m}_{fluid} + \rho_{solid}\, A_b\, r, \qquad r = a\, G_{fluid}^{\,n}
$$

(Regression rate: Zilliac & Karabeyoglu 2006, Eq. 2)

where:

- $\dot{m}_{fluid}$ is the fluid mass flow [kg/s]
- $\rho_{solid}$ is the density of the solid [kg/m$^3$]
- $A_b$ is the burn area of the port wall [m$^2$]
- $r$ is the regression rate of the solid [m/s]
- $G_{fluid}$ is the fluid mass flow over the port area [kg/(s-m$^2$)]
- $a$ is the regression rate coefficient, for $r$ in m/s and $G_{fluid}$ in kg/(s-m$^2$)
- $n$ is the regression rate exponent [-]

The port grows at $\dot V_0 = r\, A_b$, as in a solid motor.
The fluid flow follows $P_0$, and the regression rate follows the fluid flow, so all of these terms are evaluated again at each Runge–Kutta stage.

The chamber state is evaluated at the mixture ratio of the two flows.
The burn ends once the fluid or the solid runs out:

- Both flows stop together, because one component cannot burn alone.
- The gas left in the chamber keeps the last mixture ratio.

[Hybrid Regression](hybrid_regression.md) explains how the regression rate changes during the burn.

Implemented in [`HybridMotorState`][machwave.simulation.hybrid.states.HybridMotorState].

# References

1. Seidel, H. H. (1965). *Transient Chamber Pressure and Thrust in Solid Rocket Motors*. Brown Engineering Company, Inc., Huntsville, AL (DTIC AD-613962).
2. Sutton, G. P., & Biblarz, O. (2001). *Rocket Propulsion Elements* (7th ed.). Wiley.
3. Huzel, D. K., & Huang, D. H. (1967). *Design of Liquid Propellant Rocket Engines* (2nd ed.). NASA SP-125. https://ntrs.nasa.gov/citations/19710019929
4. Dahlquist, G. (1963). A special stability problem for linear multistep methods. *BIT*, 3, 27–43.
5. Zilliac, G., & Karabeyoglu, M. A. (2006). *Hybrid Rocket Fuel Regression Rate Data and Modeling*. AIAA 2006-4504.

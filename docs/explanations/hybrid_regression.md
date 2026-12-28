# Hybrid Regression

In a hybrid motor, one propellant component is stored as a fluid and the other is the solid grain.
The two only mix inside the port, so they burn in a flame inside the boundary layer over the port wall (Marxman et al. 1963).
The flame heats the solid, and the fluid flowing through the port controls how fast the wall regresses.
In a solid motor, the chamber pressure controls it.

This page explains how Machwave calculates the regression rate, how it changes as the port grows, and how it couples to the chamber pressure.

## Fluid and Solid

Either the oxidizer or the fuel can be the solid.
The role of the fluid decides the role of the solid:

| Arrangement | Fluid | Solid | Mixture ratio |
| --- | --- | --- | --- |
| Classical hybrid | Oxidizer | Fuel | $\dot{m}_{fluid} / \dot{m}_{solid}$ |
| Reverse hybrid | Fuel | Oxidizer | $\dot{m}_{solid} / \dot{m}_{fluid}$ |

The mixture ratio is always the oxidizer flow over the fuel flow.
Everything else on this page is the same for both arrangements.

## Regression Rate

The regression rate follows the mass flux of the fluid, averaged over the port:

$$
r = a\, G_{fluid}^{\,n}, \qquad G_{fluid} = \frac{\dot{m}_{fluid}}{A_{port}}
$$

(Zilliac & Karabeyoglu 2006, Eq. 2)

where:

- $r$ is the regression rate of the solid [m/s]
- $G_{fluid}$ is the fluid mass flux [kg/(s-m$^2$)]
- $\dot{m}_{fluid}$ is the fluid mass flow [kg/s]
- $A_{port}$ is the port area [m$^2$]
- $a$ is the regression rate coefficient, for $r$ in m/s and $G_{fluid}$ in kg/(s-m$^2$)
- $n$ is the regression rate exponent (dimensionless)

This law makes three simplifications:

- The mass that the solid adds along the port is not part of the flux.
- The rate is the same along the whole port, so the cross-section stays constant along the length.
- The chamber pressure and the port length have no direct effect on the rate.

The coefficients are fitted to motor firings, so they hold for one propellant combination and one range of mass flux.
Outside that range, Machwave extrapolates the law and warns once.

## Port Growth

The solid mass flow is the mass that regresses off the port wall:

$$
\dot{m}_{solid} = \rho_{solid}\, A_b\, r
$$

where:

- $\dot{m}_{solid}$ is the solid mass flow [kg/s]
- $\rho_{solid}$ is the density of the solid [kg/m$^3$]
- $A_b$ is the burn area of the port wall [m$^2$]

As the port grows, two effects oppose each other.
The burn area increases, while the mass flux decreases because the same fluid flow spreads over a larger port.
For a circular port, substituting $A_b = 2 \pi R L$ and $A_{port} = \pi R^2$ shows which one dominates:

$$
\dot{m}_{solid} = 2 \pi^{1-n}\, \rho_{solid}\, a\, L\, \dot{m}_{fluid}^{\,n}\, R^{1-2n}
$$

where:

- $R$ is the port radius [m]
- $L$ is the grain length [m]
- the other symbols are defined above

At a constant fluid flow, the exponent $n$ therefore decides how the solid flow changes during the burn:

| Exponent | Solid mass flow as the port grows |
| --- | --- |
| $n < 0.5$ | Increases |
| $n = 0.5$ | Constant |
| $n > 0.5$ | Decreases |

As a result, the mixture ratio shifts during the burn even when the fluid flow is constant.
The [example motor](https://github.com/felipebogaertsm/machwave/blob/master/examples/n2o_htpb_hybrid_motor.py) burns nitrous oxide with hydroxyl-terminated polybutadiene (HTPB) in a port 40 mm in diameter and 450 mm long, at about 0.5 kg/s of oxidizer.
Its exponent is $n = 0.347$, so the mixture becomes more fuel-rich during the burn:

| Quantity | 0.2 s | Burnout |
| --- | --- | --- |
| Oxidizer mass flux [kg/(s-m$^2$)] | 391 | 91 |
| Regression rate [mm/s] | 1.49 | 0.90 |
| Burn area [cm$^2$] | 574 | 1188 |
| Mixture ratio | 6.4 | 5.1 |

## Coupling with the Chamber Pressure

So far, the fluid flow has been taken as known.
In a pressure-fed motor it depends on the chamber pressure, because the difference between the injector inlet pressure and the chamber pressure drives the flow.
This closes a loop:

1. The chamber pressure sets the fluid flow through the injector.
2. The fluid flow and the port area set the mass flux, and the mass flux sets the regression rate.
3. The regression rate and the burn area set the solid flow and the growth of the port volume.
4. Both flows and the volume growth enter the [mass balance](mass_balance.md#hybrid-rocket-motor), which sets the chamber pressure.

The chamber pressure therefore acts on the regression rate only through the fluid flow.
A rise in chamber pressure reduces the fluid flow, and the solid flow falls with it.
In a solid motor the sign is the opposite, because Saint Robert's law raises the burn rate with pressure.

Within one time step, the quantities advance as follows:

| Quantity | Evaluated |
| --- | --- |
| Port area and burn area | Once, at the web distance at the start of the step |
| Properties of the combustion products | Once, at the chamber pressure and mixture ratio at the start of the step |
| Fluid flow, regression rate, solid flow and volume growth | At the chamber pressure of each Runge–Kutta stage |
| Web distance | Once, with the regression rate at the start of the step |

In the step that empties the tank, the web distance advances only while the fluid lasts.

The burn area and the port area come from the same regression map as a solid grain, described in [Grain Regression](grain_regression.md).
Only the port wall burns, and all segments are identical, so a single web distance describes the whole grain.

## Implementation

| Part | Implemented in |
| --- | --- |
| Regression rate law and the roles of the components | [`HybridPropellant`][machwave.models.propellants.HybridPropellant] |
| Motor assembly and grain requirements | [`HybridMotor`][machwave.models.motors.HybridMotor] |
| Injector and chamber geometry | [`HybridMotorThrustChamber`][machwave.models.thrust_chamber.HybridMotorThrustChamber] |
| Port flow and coupling over a time step | [`HybridMotorState`][machwave.simulation.hybrid.states.HybridMotorState] |
| Recorded histories | [`HybridSimulationResult`][machwave.simulation.hybrid.results.HybridSimulationResult] |

## References

1. Zilliac, G., & Karabeyoglu, M. A. (2006). *Hybrid Rocket Fuel Regression Rate Data and Modeling*. AIAA 2006-4504.
2. Marxman, G. A., Wooldridge, C. E., & Muzzy, R. J. (1963). *Fundamentals of Hybrid Boundary Layer Combustion*. AIAA Preprint 63-505.

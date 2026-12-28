# Grain Regression

In a solid rocket motor, the burning propellant generates combustion products, mostly gas, that raise the chamber pressure.
In order to determine the chamber pressure, and therefore the thrust, the burn area needs to be calculated at every instant of the operation.

The burn area is the area of all the exposed propellant grain surfaces.
It can be determined by grain regression, which is a purely geometric analysis of how the grain shape evolves as the propellant burns.
This page explains how Machwave does grain regression.

![Burning surface of a tubular grain receding from the port to the casing](../assets/explanations/grain_regression/regression_animation.svg)

In Machwave, the burn of every grain is described by a single map that gives, for each point of the propellant, its distance from the surface that burns at ignition.
For simple geometries - such as BATES, this map can be written in closed form.
For more complex shapes, it is computed numerically with the fast marching method.

The sections below first introduce the web distance and the assumptions behind the regression, then describe both methods, how the burn area is obtained from this map, and how the simulation uses the result.

## Burning Contours

Machwave regresses every grain according to Piobert's law, with the burning surface receding in parallel layers (Sutton & Biblarz, Section 12.3).
The model makes three assumptions:

- The whole initial burning surface ignites at the same instant.
- The burn rate is uniform over the burning surface at each instant. Erosive burning along the port is not modeled.
  Machwave warns when the mass flux or the initial port-to-throat area ratio passes the non-erosive limit given by Rogers (2005).
- The propellant is homogeneous, with no voids or cracks.

Under these assumptions, the burning surface at a web distance $w$ is the initial burning surface offset by $w$ into the propellant.

![Burning surface of a star grain every 2 mm of web](../assets/explanations/grain_regression/parallel_layers.svg)

*Star grain with an outer diameter of 41 mm and five points, each 12 mm long and 6 mm wide at the base.*

## Regression as a Distance Map

One way to track the burning surface is to construct a new offset surface at every web distance.
Machwave instead computes, once, the web distance at which the burning surface reaches each point of the propellant.
Because the surface moves at the same rate everywhere, this is the distance from the point to the nearest point of the initial burning surface.
For example, a point 5 mm from the initial burning surface starts burning when $w$ = 5 mm.
The result is a map over the whole grain, called the regression map:

$$
T(\mathbf{x}) = \min_{\mathbf{s} \in S_0} \lVert \mathbf{x} - \mathbf{s} \rVert
$$

where:

- $T$ is the regression map, the web distance at which the burning surface reaches $\mathbf{x}$ [m]
- $\mathbf{x}$ is a point of the propellant [m]
- $S_0$ is the initial burning surface

The burning surface at any web distance $w$ is then the contour $T = w$ of the map, like a contour line on a topographic map.
Since the map depends only on the initial geometry, it does not change during the burn.
Once it is known, every quantity the simulation needs can be read from it at a given web distance:

| Quantity | Read from the map |
|---|---|
| Burning surface | The points where $T = w$ |
| Remaining propellant | The points where $T > w$ |
| Burn area | The area of the surface $T = w$ |
| Web thickness | The largest value of $T$ |

The animation below illustrates this for the star grain.
The burning surface sweeps across the regression map, and darker bands correspond to regions that burn later.
The burn area falls slowly, from 85.8 cm² at ignition to 72.4 cm² at 8.5 mm, where the arcs around the five tips reach the casing.
After that point, the burning surface breaks into slivers, which shrink until the web thickness of 12.9 mm is reached.

![Burning surface sweeping the regression map of a star grain, with its burn area](../assets/explanations/grain_regression/regression_map_animation.svg)

With this formulation, grain regression reduces to obtaining the regression map.

## Closed Form

The regression map can be written in closed form when the initial burning surface is made of shapes whose offsets keep the same form, such as cylinders and flat faces.
The map is then the smallest of the distances to each of these shapes.
A BATES segment is an example.
Its core is a cylinder and its end faces are flat, so the distance from a point to the initial burning surface is the smallest of its distances to the core and to the two end faces:

$$
T(r, z) = \min\!\left(r - \frac{d_0}{2},\; z,\; L_0 - z\right)
$$

where:

- $r$ is the radial position [m]
- $z$ is the axial position from one end face [m]
- $d_0$ is the initial core diameter [m]
- $L_0$ is the initial segment length [m]

The core diameter, segment length, burn area and web thickness then follow from the usual BATES equations.
BATES is currently the only geometry Machwave computes in closed form, in [`BatesSegment`][machwave.models.grain.geometries.bates.BatesSegment].

## Fast Marching Method

For most other shapes, the burning surface changes topology during the burn, as tips round off, neighbouring ports merge and slivers form against the casing.
A closed form would need a separate set of equations for each phase and each shape, so Machwave computes the regression map numerically, and a new geometry only needs to describe its port.
The price is a small numerical error, between 0.01 % and 0.3 % of the burn area (see [Accuracy](#accuracy)), and one solve per segment before the simulation starts, where a closed form is exact and costs a few arithmetic operations.

![Star, rod and tube, multi-port and D-grain cross-sections regressing](../assets/explanations/grain_regression/geometry_animations.svg)

The numerical method relies on a property of the regression map.
Because the burning surface moves at unit speed along its normal, the map satisfies the Eikonal equation (Sethian, 1999):

$$
\lvert \nabla T \rvert = 1, \qquad T = 0 \text{ on the initial burning surface}
$$

The fast marching method solves this equation on a grid, in a single pass that moves outward from the initial burning surface.
Willcox et al. (2007) applied the same distance function to grain burnback.

### Solver Input

The cross-section is sampled on a square grid of nodes spanning the outer diameter, with lengths expressed as fractions of the outer radius.
Each geometry describes its port to the solver through the port wall distance $\varphi$, which is the signed distance from each node to the port wall:

$$
\varphi(\mathbf{x}) =
\begin{cases}
-d(\mathbf{x}, \Gamma) & \text{in the port} \\
+d(\mathbf{x}, \Gamma) & \text{in the propellant}
\end{cases}
$$

where:

- $\varphi$ is the port wall distance [fraction of the outer radius]
- $\Gamma$ is the port wall
- $d$ is the distance to the nearest point of $\Gamma$ [fraction of the outer radius]

![Port wall distance of a tube on a 13-node grid, negative in the port](../assets/explanations/grain_regression/port_wall_distance.svg)

*Tube with a port radius of 0.4 on a 13-node grid, kept small to show each node. Red is negative (port) and blue positive (propellant).*

Because the distance is signed, the port wall lies where $\varphi$ crosses zero, between nodes, so its position is not rounded to the node spacing.

### Marching

The nodes next to the port wall keep their input distance.
Every other node is computed from its already known neighbours by solving the discrete form of the Eikonal equation:

$$
\left(\frac{T - T_a}{h}\right)^2 + \left(\frac{T - T_b}{h}\right)^2 = 1
$$

where:

- $T$ is the value of the node being computed [fraction of the outer radius]
- $T_a$, $T_b$ are the smaller neighbour values along each axis [fraction of the outer radius]
- $h$ is the node spacing [fraction of the outer radius]

For example, with $T_a = 0.10$, $T_b = 0.14$ and $h = 0.10$, the node gets $T = 0.188$.
Taking the one-dimensional step from the nearer neighbour would give 0.20, which overestimates the distance when the surface arrives at an angle to the grid.

The update uses only neighbours with smaller values, so the method fixes the nodes in order of increasing $T$.
The map is completed in a single pass, at a cost of order $N \log N$ for $N$ nodes.

![Nodes of a star grain fixed in order of distance from the port wall](../assets/explanations/grain_regression/fast_marching_animation.svg)

*Star grain on a 41-node grid, kept small to show each node.*

Because the solution is computed on a grid, three approximations remain:

- The map is known at the nodes. Between nodes it is interpolated linearly.
- A feature narrower than one node spacing is rounded.
- The burn area is tabulated at fixed web levels and interpolated linearly between them.

## Inhibited Surfaces

So far, the initial burning surface has been taken as known.
In practice, it depends on which surfaces of the segment are inhibited.
Each segment has four surfaces that can be inhibited or exposed, and this choice determines the initial burning surface from which the map starts:

| Surface | Inhibited | Exposed |
|---|---|---|
| Outer surface | The casing is a wall, and the burning surface ends on it. | The outer surface joins the initial burning surface. |
| Port wall | The port wall does not burn. | The port wall is the initial burning surface. |
| End faces | The segment keeps its length at that end. | The end face burns and recedes by the web distance. |

The effect on the burn can be large.
The same star grain has a web thickness of 12.9 mm, 7.2 mm or 16.7 mm, depending on which surfaces burn:

![Star grain regressing with three sets of inhibited surfaces](../assets/explanations/grain_regression/inhibited_surfaces.svg)

*Burning surface every 1.5 mm of web. Dark lines are inhibited surfaces.*

## Burn Area from the Map

Once the regression map is known, the burn area, the face area and the volume must be extracted from it at each web distance.
For a segment whose cross-section does not change along its length, a two-dimensional map is sufficient.
In this case, the burning perimeter $P(w)$ is the length of the contour $T = w$.
It is traced between nodes using marching squares and cut wherever it meets an inhibited surface.

![Burning surface at six web levels of a tube on a 101-node grid](../assets/explanations/grain_regression/web_levels.svg)

The face area is then obtained as the initial face area minus the area swept by the burning perimeter:

$$
A_f(w) = A_{f,0} - \int_0^w P(w')\,dw'
$$

where:

- $A_f$ is the face area, the propellant area of the cross-section [m²]
- $A_{f,0}$ is the initial face area, the casing area minus the initial port area [m²]
- $P$ is the burning perimeter [m]

The burn area is the lateral surface plus the exposed end faces:

$$
A_b(w) = P(w)\,L(w) + n_e\,A_f(w), \qquad L(w) = L_0 - n_e\,w
$$

where:

- $n_e$ is the number of exposed end faces (dimensionless)
- $L$ is the segment length [m]

From these, the volume is $V = L\,A_f$, and the port area is the casing area minus the face area.
Since the face area is computed from the same perimeter as the burn area, the volume lost per unit of web equals the burn area, $dV/dw = -A_b$.
This keeps the propellant mass and the mass flow consistent throughout the burn.

## Grains That Vary Along the Length

Some grains, such as a conical port or a finocyl, have a cross-section that changes along the axis.
In these grains, the burning surface also moves axially inside the propellant, and a two-dimensional map can no longer describe it.
These segments therefore solve the same Eikonal equation on a volume, built as a stack of axial slices of the cross-section grid.
The table below compares the two cases:

| | Constant cross-section (2D) | Varying cross-section (3D) |
|---|---|---|
| Map | Cross-section | Volume |
| End faces | The length shortens, $L = L_0 - n_e\,w$ | Part of the initial burning surface |
| Burn area | Contour length times length, plus end faces | Area of the surface $T = w$, meshed with marching cubes (Lorensen & Cline, 1987) |
| Volume | Length times face area | Propellant nodes counted at each web level |
| Port area | One value | One value per slice. The mass flux uses the smallest. |

![Section of a conical grain regressing, with its burn area](../assets/explanations/grain_regression/conical_animation.svg)

*Port diameter of 22 mm at the nozzle end and 8 mm at the bulkhead end, in a segment 68 mm long with an outer diameter of 41 mm.*

For this grain, the burn area starts to fall at 10.6 mm, when the burning surface reaches the casing at the nozzle end.
The remaining propellant is a wedge against the casing, which burns out at 14.9 mm.

## Coupling with the Simulation

The geometry at a given web distance does not depend on how fast the grain burned to reach it.
For this reason, the simulation uses the web distance, in place of time, as the independent variable of the grain.
The regression is solved once, before the simulation starts, and stored as a function of $w$.
During the simulation, each time step advances the web distance using the burn rate at the current chamber pressure:

$$
w_{n+1} = w_n + r(P_0)\,\Delta t
$$

where:

- $w$ is the web distance [m]
- $r$ is the burn rate, from Saint Robert's law (see [Mass Balance](mass_balance.md#solid-rocket-motor)) [m/s]
- $P_0$ is the chamber stagnation pressure [Pa]
- $\Delta t$ is the time step [s]

When a grain has several segments, all of them share the same web distance.
In a hybrid motor, $r$ is the regression rate described in [Hybrid Regression](hybrid_regression.md).

## Accuracy

A tube is the cross-section of a BATES segment, so solving a tube with the fast marching method and comparing it with the closed form gives a direct measure of the numerical error.
The chart below shows the largest burn area error over the first 97 % of the web thickness, for a BATES segment with an outer diameter of 41 mm, a core diameter of 15 mm and a length of 68 mm.

![Largest burn area error against grid resolution](../assets/explanations/grain_regression/accuracy.svg)

In 2D, the error halves each time the grid resolution doubles, from 0.12 % at 100 nodes to 0.013 % at the default of 800 nodes.
In 3D, the error stays near 0.3 % between 100 and 200 nodes.

Locally, the burn area is least accurate in three situations:

| Limit | Cause |
|---|---|
| Sharp tips narrower than a node spacing | A star point or fin edge narrower than one node spacing is rounded between nodes. Marching cubes also cuts sharp edges in 3D. |
| Casing contact | The burning perimeter drops when the burning surface reaches an inhibited casing, and the table spreads the drop over one web interval. |
| Last node spacing before 3D burnout | The last burning surface is smaller than a node spacing, so marching cubes resolves it with few triangles. |

## Implementation

The table below lists where each part of the method is implemented:

| Part | Implemented in |
|---|---|
| Segment interface and inhibited surfaces | [`GrainSegment`][machwave.models.grain.segment.GrainSegment], [`Grain`][machwave.models.grain.base.Grain] and [`InhibitedSurfaces`][machwave.models.grain.segment.InhibitedSurfaces] |
| Closed form | [`BatesSegment`][machwave.models.grain.geometries.bates.BatesSegment] |
| Constant cross-section geometries | Subclasses of [`FMMGrainSegment2D`][machwave.models.grain.fmm._2d.FMMGrainSegment2D] |
| Varying cross-section geometries | Subclasses of [`FMMGrainSegment3D`][machwave.models.grain.fmm._3d.FMMGrainSegment3D] |
| Limits for non-erosive burning | [`machwave.core.erosive_burning`][machwave.core.erosive_burning] |

The fast marching method comes from `scikit-fmm`, and marching squares and cubes come from `scikit-image`, both included in the `fmm` extra.

## References

1. Sutton, G. P., & Biblarz, O. (2017). *Rocket Propulsion Elements* (9th ed.). Wiley. Section 12.3.
2. Sethian, J. A. (1999). *Level Set Methods and Fast Marching Methods* (2nd ed.). Cambridge University Press.
3. Willcox, M. A., Brewster, M. Q., Tang, K. C., & Stewart, D. S. (2007). Solid Propellant Grain Design and Burnback Simulation Using a Minimum Distance Function. *Journal of Propulsion and Power*, 23(2). https://doi.org/10.2514/1.22937
4. Lorensen, W. E., & Cline, H. E. (1987). Marching Cubes: A High Resolution 3D Surface Construction Algorithm. *ACM SIGGRAPH Computer Graphics*, 21(4), 163-169.
5. Rogers, C. E. (2005, January). Erosive Burning Design Criteria for High Power and Experimental/Amateur Solid Rocket Motors. *High Power Rocketry*.

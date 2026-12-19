# Grain Regression

In a solid rocket motor, the burning propellant generates combustion products, mostly gas, that raise the chamber pressure.
In order to determine the chamber pressure, and therefore the thrust, the burn area needs to be calculated at every instant of the operation.

The burn area is the area of all the exposed propellant grain surfaces.
It can be determined by grain regression, which is a purely geometric analysis of how the grain shape evolves as the propellant burns.
This page explains how Machwave does grain regression, including how it tracks the burning surface over time for different geometries.

![Burning surface of a tubular grain receding from the port to the casing](../assets/explanations/grain_regression/regression_animation.svg)

In Machwave, the burn of every grain is described by a single map that gives, for each point of the propellant, its distance from the surface that burns at ignition.
For simple geometries - such as BATES, this map can be written in closed form.
For more complex shape, it is computed numerically with the fast marching method.
The sections below first introduce the web distance and the assumptions behind the regression, then describe both methods, how the burn area is obtained from this map, and how the simulation uses the result.

## Burning Contours

Machwave regresses every grain according to Piobert's law, with the burning surface receding in parallel layers (Sutton & Biblarz, Section 12.3).
The model makes three assumptions:

- The whole initial burning surface ignites at the same instant.
- The burn rate is uniform over the burning surface at each instant. Erosive burning along the port is not modeled.
- The propellant is homogeneous, with no voids or cracks that would open new surface.

Under these assumptions, the burning surface at a web distance $w$ is the initial burning surface offset by $w$ into the propellant.

![Burning surface of a star grain every 2 mm of web](../assets/explanations/grain_regression/parallel_layers.svg)

*Star grain with an outer diameter of 41 mm and five points, each 12 mm long and 6 mm wide at the base.*

## Regression as a Distance Map

If the burning surface at $w$ is the initial surface offset by $w$, it is also the set of points located at a distance $w$ from the initial burning surface.
This allows the whole burn to be described by a single scalar field, called the regression map.
For each point of the propellant, the regression map gives its distance to the initial burning surface:

$$
T(\mathbf{x}) = \min_{\mathbf{s} \in S_0} \lVert \mathbf{x} - \mathbf{s} \rVert
$$

where:

- $T$ is the regression map, the web distance at which the burning surface reaches $\mathbf{x}$ [m]
- $\mathbf{x}$ is a point of the propellant [m]
- $S_0$ is the initial burning surface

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
Machwave uses two methods for this, and they differ only in how the map is obtained:

| | Closed form | Fast marching method |
|---|---|---|
| Map | Written by hand for one shape | Solved on a grid from the port shape |
| Shapes | BATES | Any port, in a cross-section or a volume |
| Error | None | 0.01 % to 0.3 % of the burn area (see [Accuracy](#accuracy)) |
| Cost | A few arithmetic operations per call | One solve per segment, then table lookups |
| Dependencies | None | The `fmm` extra |

## BATES in Closed Form

BATES is the one shape in Machwave whose regression map is written by hand.
This is possible because the offset of a cylinder is another cylinder, and the offset of a flat face is another flat face.
The distance from a point to the initial burning surface is therefore the smallest of its distances to the core and to the two end faces:

$$
T(r, z) = \min\!\left(r - \frac{d_0}{2},\; z,\; L_0 - z\right)
$$

where:

- $r$ is the radial position [m]
- $z$ is the axial position from one end face [m]
- $d_0$ is the initial core diameter [m]
- $L_0$ is the initial segment length [m]

From this map, the geometry at any web distance follows directly.
The core diameter grows by twice the web distance, and each end face recedes by the web distance:

$$
d(w) = d_0 + 2w, \qquad L(w) = L_0 - 2w
$$

The burn area is the sum of the core surface and the two end faces:

$$
A_b(w) = \pi\, d(w)\, L(w) + 2\,\frac{\pi}{4}\left(D^2 - d(w)^2\right)
$$

where:

- $A_b$ is the burn area [m²]
- $D$ is the outer diameter [m]
- $d$ is the core diameter [m]
- $L$ is the segment length [m]

The segment is consumed when the core reaches the casing or when the two end faces meet, whichever happens first:

$$
w_{max} = \min\!\left(\frac{D - d_0}{2},\; \frac{L_0}{2}\right)
$$

These equations are implemented in [`BatesSegment`][machwave.models.grain.geometries.bates.BatesSegment].

As the burn progresses, the core surface grows while the end faces shrink.
The animation below shows both contributions for a segment with $D$ = 41 mm, $d_0$ = 15 mm and $L_0$ = 68 mm.
For this segment, the burn area starts at 54.9 cm², rises to a peak of 62.5 cm² and ends at 54.1 cm².

![Section of a BATES segment regressing, with the core and end face burn areas](../assets/explanations/grain_regression/bates_animation.svg)

## Other Shapes

For other shapes, the burning surface changes topology during the burn, as tips round off, neighbouring ports merge and slivers form against the casing.
A closed-form solution would need a separate set of equations for each phase between these events, and a new set for every shape.
To avoid this, Machwave computes the regression map numerically for every shape other than BATES.
With this approach, a new geometry only needs to describe its port.

![Star, rod and tube, multi-port and D-grain cross-sections regressing](../assets/explanations/grain_regression/geometry_animations.svg)

## Fast Marching Method

The numerical method relies on a property of the regression map.
Because the burning surface moves at unit speed along its normal, the map satisfies the Eikonal equation (Sethian, 1999):

$$
\lvert \nabla T \rvert = 1, \qquad T = 0 \text{ on the initial burning surface}
$$

The fast marching method solves this equation on a grid, in a single pass that moves outward from the initial burning surface.
Willcox et al. (2007) applied the same distance function to grain burnback.
The following subsections describe the grid, the input the solver receives from each geometry, and how the solution advances from node to node.

### Grid

The cross-section is sampled on a square grid of nodes that spans the outer diameter.
All lengths on the grid are expressed as fractions of the outer radius, so the casing is always the circle $r = 1$.
The number of nodes per axis is called the grid resolution.

### Solver Input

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

A signed distance allows the port wall to be placed between nodes.
Along a grid line, the wall is located where the linear interpolation of $\varphi$ crosses zero:

$$
x_w = x_i + (x_{i+1} - x_i)\,\frac{\varphi_i}{\varphi_i - \varphi_{i+1}}
$$

where:

- $x_w$ is the port wall position [fraction of the outer radius]
- $x_i$, $x_{i+1}$ are the positions of two neighbouring nodes [fraction of the outer radius]
- $\varphi_i$, $\varphi_{i+1}$ are their port wall distances, of opposite signs [fraction of the outer radius]

As an example, consider the middle row of the tube.
The node at $x = -0.500$ has $\varphi = +0.100$, and the node at $x = -0.333$ has $\varphi = -0.067$.
Interpolating between them places the port wall at $x_w = -0.400$, which is the exact port radius.
A map that only flags each node as port or propellant would place the wall on a node instead, up to one node spacing (0.167) away from its true position.

![One cell of the tube, with the port wall between two nodes](../assets/explanations/grain_regression/one_cell.svg)

The ports themselves are built from exact distances to circles, polygons, annular sectors and solids of revolution.
When a grain has several ports, their distances are combined by taking the pointwise minimum, which remains exact in the propellant.

### Marching

The idea behind the marching step is easiest to see in one dimension.
There, the Eikonal equation reduces to $\lvert dT/dx \rvert = 1$, which means that each node is one node spacing farther from the port wall than its neighbour on the port side.
Consider a row of nodes spaced 0.10 apart, with the port wall at $x = 0.40$:

| Node position $x$ | 0.35 | 0.45 | 0.55 | 0.65 |
|---|---|---|---|---|
| Port wall distance $\varphi$ (input) | −0.05 | +0.05 | | |
| Regression map $T$ (output) | −0.05 | 0.05 | 0.15 | 0.25 |

The two nodes next to the wall keep the distance given as input.
Every other node is then computed from the node before it, as $T_{i+1} = T_i + h$.

In two dimensions, a node can be reached along both axes, and the one-dimensional step is no longer enough.
The value of the node is instead found by solving the discrete form of the Eikonal equation:

$$
\left(\frac{T - T_a}{h}\right)^2 + \left(\frac{T - T_b}{h}\right)^2 = 1
$$

where:

- $T$ is the value of the node being computed [fraction of the outer radius]
- $T_a$, $T_b$ are the smaller neighbour values along each axis [fraction of the outer radius]
- $h$ is the node spacing [fraction of the outer radius]

For example, with $T_a = 0.10$, $T_b = 0.14$ and $h = 0.10$, the node gets $T = 0.188$.
Taking the one-dimensional step from the nearer neighbour would give 0.20, which overestimates the distance when the surface arrives at an angle to the grid.

An important property of this update is that it uses only neighbours with smaller values.
This allows the method to fix the nodes in order of increasing $T$.
At each step, the node with the smallest tentative value is taken as final, and its neighbours are updated from it.
In this way, the map is completed in a single pass, at a cost of order $N \log N$ for $N$ nodes.
Machwave uses the `scikit-fmm` solver, which applies the second-order form of the update wherever two nodes are available along an axis.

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
| Outer surface | The casing is a wall, and the burning surface ends on it. Default. | The outer surface joins the initial burning surface. |
| Port wall | The port wall does not burn. | The port wall is the initial burning surface. Default. |
| End faces | The segment keeps its length at that end. | The end face burns and recedes by the web distance. Default. |

The effect on the burn can be large.
The same star grain has a web thickness of 12.9 mm, 7.2 mm or 16.7 mm, depending on which surfaces burn:

![Star grain regressing with three sets of inhibited surfaces](../assets/explanations/grain_regression/inhibited_surfaces.svg)

*Burning surface every 1.5 mm of web. Dark lines are inhibited surfaces.*

Two particular cases are worth noting.
An end burner, with no burning surface in its cross-section, regresses only along its length, and its burn area is the face area times the number of exposed end faces.
A BATES segment, on the other hand, always has an inhibited outer surface and two exposed end faces.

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

Both tables are built once per segment, at evenly spaced web levels from zero to the web thickness, and the simulation interpolates them linearly.

## Grains That Vary Along the Length

Some grains, such as a conical port or a finocyl, have a cross-section that changes along the axis.
In these grains, the burning surface also moves axially inside the propellant, and a two-dimensional map can no longer describe it.
These segments therefore solve the same Eikonal equation on a volume, built as a stack of axial slices of the cross-section grid.
The table below compares the two cases:

| | Constant cross-section (2D) | Varying cross-section (3D) |
|---|---|---|
| Map | Cross-section | Volume |
| Default grid | 800 nodes per axis | 100 nodes per axis, 166 slices for the example length |
| End faces | The length shortens, $L = L_0 - n_e\,w$ | Part of the initial burning surface |
| Burn area | Contour length times length, plus end faces | Area of the surface $T = w$, meshed with marching cubes (Lorensen & Cline, 1987) |
| Volume | Length times face area | Propellant nodes counted at each web level |
| Port area | One value | One value per slice. The mass flux uses the smallest. |
| Web levels | 400 | 200 |

Two details are specific to the three-dimensional case.
First, an exposed end face can only burn if there is void past it, so the map is solved with one void slice beyond each exposed end.
Second, the port wall distance of the conical grain is computed as the distance to its meridian section, a trapezoid.
This is valid because the nearest point of a surface of revolution always lies in the same meridian plane.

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

At every step, the simulation reads four quantities from each grain segment:

| Quantity | Used for |
|---|---|
| Burn area $A_b(w)$ | Mass flow generated by the grain |
| Propellant volume $V(w)$ | Free chamber volume and propellant mass |
| Port area $A_p(w)$ | Mass flux through the port |
| Web thickness $w_{max}$ | The web distance at which the segment is consumed |

When a grain has several segments, all of them share the same web distance.

## Accuracy

A tube is the cross-section of a BATES segment, so solving a tube with the fast marching method and comparing it with the closed form gives a direct measure of the numerical error.
The chart below shows the largest burn area error over the first 97 % of the web thickness, for the BATES example used above.

![Largest burn area error against grid resolution](../assets/explanations/grain_regression/accuracy.svg)

In 2D, the error halves each time the grid resolution doubles, from 0.12 % at 100 nodes to 0.013 % at the default of 800 nodes.
In 3D, the error stays near 0.3 % between 100 and 200 nodes.

Locally, the burn area is least accurate in three situations:

| Limit | Cause |
|---|---|
| Sharp tips narrower than a node spacing | A star point or fin edge narrower than one node spacing is rounded between nodes. Marching cubes also cuts sharp edges in 3D. |
| Casing contact | The burning perimeter drops when the burning surface reaches an inhibited casing, and the table spreads the drop over one web interval. In the tube at 800 nodes, the burn area matches the closed form to 0.01 % until 0.03 mm before burnout, then falls to 19 cm² at burnout while the closed form holds 54.1 cm². |
| Last node spacing before 3D burnout | The last burning surface is smaller than a node spacing, so marching cubes resolves it with few triangles. |

## Implementation

The table below lists where each part of the method is implemented:

| Part | Implemented in |
|---|---|
| Segment interface | [`GrainSegment`][machwave.models.grain.base.GrainSegment], grouped in a [`Grain`][machwave.models.grain.base.Grain] |
| Inhibited surfaces | [`InhibitedSurfaces`][machwave.models.grain.base.InhibitedSurfaces] |
| Closed form | [`BatesSegment`][machwave.models.grain.geometries.bates.BatesSegment] |
| Port wall distance | [`get_port_wall_distance`][machwave.models.grain.fmm.base.FMMGrainSegment.get_port_wall_distance] in each geometry, from `machwave.core.signed_distance` |
| Initial burning surface | [`get_masked_face`][machwave.models.grain.fmm.base.FMMGrainSegment.get_masked_face] |
| Regression map | [`get_regression_map`][machwave.models.grain.fmm.base.FMMGrainSegment.get_regression_map] |
| 2D tables | [`get_burn_area_interpolator`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_burn_area_interpolator] and [`get_face_area_interpolator`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_face_area_interpolator] |
| 3D tables | [`get_burn_area_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_burn_area_interpolator] and [`get_volume_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_volume_interpolator] |

A fast marching segment is processed in four steps.
First, the geometry returns the port wall distance.
Then, the inhibited surfaces are applied, the map is solved, and the tables are built.
The 2D geometries are subclasses of [`FMMGrainSegment2D`][machwave.models.grain.fmm._2d.FMMGrainSegment2D], and the 3D geometries are subclasses of [`FMMGrainSegment3D`][machwave.models.grain.fmm._3d.FMMGrainSegment3D].
The fast marching method comes from `scikit-fmm`, and marching squares and cubes come from `scikit-image`, both included in the `fmm` extra.

## References

1. Sutton, G. P., & Biblarz, O. (2017). *Rocket Propulsion Elements* (9th ed.). Wiley. Section 12.3.
2. Sethian, J. A. (1999). *Level Set Methods and Fast Marching Methods* (2nd ed.). Cambridge University Press.
3. Willcox, M. A., Brewster, M. Q., Tang, K. C., & Stewart, D. S. (2007). Solid Propellant Grain Design and Burnback Simulation Using a Minimum Distance Function. *Journal of Propulsion and Power*, 23(2). https://doi.org/10.2514/1.22937
4. Lorensen, W. E., & Cline, H. E. (1987). Marching Cubes: A High Resolution 3D Surface Construction Algorithm. *ACM SIGGRAPH Computer Graphics*, 21(4), 163-169.

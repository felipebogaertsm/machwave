# Grain Regression

At every time step the [simulation loop](simulation_loop.md) reads the burn area and the propellant volume of each grain segment at the current web burned.
They set the mass generation rate and the free chamber volume of the [mass balance](mass_balance.md#solid-rocket-motor).
The port area gives the mass flux in the results.
Regression analysis computes these three as functions of web burned.
Machwave has two kinds of regression analysis.

Closed form:

- [BATES][machwave.models.grain.geometries.bates.BatesSegment]

![Animated grain regression](../assets/explanations/grain_regression/regression_animation.svg)

Numerical, with the fast marching method (Sethian, 1999):

- [Star][machwave.models.grain.geometries.star.StarGrainSegment] (2D)
- [Wagon wheel][machwave.models.grain.geometries.wagon_wheel.WagonWheelGrainSegment] (2D)
- [Multi-port][machwave.models.grain.geometries.multi_port.MultiPortGrainSegment] (2D)
- [D grain][machwave.models.grain.geometries.d_grain.DGrainSegment] (2D)
- [Rod-and-tube][machwave.models.grain.geometries.rod_and_tube.RodAndTubeGrainSegment] (2D)
- [Conical][machwave.models.grain.geometries.conical.ConicalGrainSegment] (3D)
- [Finocyl][machwave.models.grain.geometries.finocyl.FinocylGrainSegment] (3D)
- [Any geometry through STL import][machwave.models.grain.fmm.stl.FMMSTLGrainSegment] (3D)

![Port geometries regressing](../assets/explanations/grain_regression/geometry_animations.svg)

The rest of the page is about the numerical kind.

The burning surface recedes along its local normal (Piobert's law), so its shape after a web $w$ has burned is the set of points at distance $w$ from the initial burning surface.
The regression is therefore a distance field.
Each point holds the web at which the front reaches it, and every quantity above is read from the level sets of that field.
The fast marching method computes that distance at every node of a grid.
The field stays defined where fronts merge or reach the casing, so those events need no special case.

A 2D segment has one cross-section along its length, so the distance is solved on a square grid of nodes over that cross-section.
The regression runs in three steps, in this order:

1. **Sign.** The geometry describes its port wall as a signed distance.
2. **Inhibit.** Inhibited surfaces are removed from that field, and the port is clipped at the casing. The result is the seed.
3. **Solve.** The fast marching method computes the distance from the initial burning surface, the zero level of the seed, over the whole cross-section.

## Sign

A 0/1 map can only say whether a node is port or propellant.
The solver then puts the wall on the port nodes, so the ignition front is a staircase through them with its corners cut diagonally.
The staircase does not shrink with the grid.
A circular port of 30.71 mm traces 4.4% to 5.3% long on 200 to 800 nodes.
A signed distance carries the position of the wall between nodes.

A 2D geometry returns the signed distance $\varphi$ to its port wall at every node.
It is negative in the port, positive in the propellant, and close to the true distance within one node spacing of the wall.
Circles, line segments, polygons and annular sectors have exact signed distances.
A port made of several shapes is their union, the minimum of their fields.
The minimum is enough where shapes overlap, because the solver reads only the sign of $\varphi$ and where it crosses zero.

On an edge between a port node $i$ and a propellant node $j$, the fast marching method places the wall where the linear interpolation of $\varphi$ crosses zero:

$$
\theta = \frac{\varphi_i}{\varphi_i - \varphi_j}
$$

where:

- $\theta$ is the position of the wall along the edge, as a fraction of the node spacing from node $i$ (dimensionless)
- $\varphi_i$ is the signed distance at the port node [m]
- $\varphi_j$ is the signed distance at the propellant node [m]

Nodes at $\varphi_i = -0.3$ and $\varphi_j = +0.7$ node spacings put the wall at $\theta = 0.3$ of the cell.
A 0/1 map, with 0 in the port and 1 in the propellant, gives the same edge $\varphi_i = 0$ and $\varphi_j = 1$, so $\theta = 0$ and the wall lies on node $i$.

A straight wall has a linear signed distance, so the interpolation places it exactly.
A curved wall converges at second order in the node spacing.
The zero level of a circular seed traces 0.026%, 0.0065%, 0.0016% and 0.0004% short at 101, 201, 401 and 801 nodes.
For the 30.71 mm port on 400 nodes, the solved front traces 96.49 mm at ignition against 96.48 mm exact.

![Sign step](../assets/explanations/grain_regression/sign.svg)

## Inhibit

Inhibition is a property of the segment, so a geometry returns only its port and knows nothing of the casing or of inhibited surfaces.
The segment applies the same four cases to every geometry, so a new geometry gets all of them with no code of its own.

The inhibit step turns the signed distance into the seed and the mask.
A masked node takes no part in the solve.
For a casing of radius $R$, at a node of radius $r$, the cases are:

| Case | Seed | Mask |
| --- | --- | --- |
| Always | $\max(\varphi, r - R)$ | |
| Outer surface exposed | $\min(\max(\varphi, r - R), R - r)$ | Outside the casing unmasked for the solve, masked again after it |
| Outer surface inhibited | | Outside the casing |
| Port inhibited | | Nodes with $\max(\varphi, r - R) < 0$ |

$r - R$ is the signed distance to the casing, negative inside it.
The maximum is the intersection of the port and the casing disk, so a port that crosses the casing ends exactly on it.
The minimum with $R - r$ adds the casing to the initial burning surface.

A D grain slot crosses the casing.
Take a node of such a slot just outside the casing, at $r = 1.02 R$ with $\varphi = -0.20 R$.
Its seed is $\max(-0.20, 0.02) R = 0.02 R$.
The node reads as propellant, and an inhibited outer surface masks it.
With the outer surface exposed, the same node holds $\min(0.02, -0.02) R = -0.02 R$, inside the burning region.
A propellant node at $r = 0.5 R$ with $\varphi = 0.3 R$ keeps $0.3 R$ in every case.

![Inhibit step](../assets/explanations/grain_regression/inhibit.svg)

## Solve

The burn rate changes in time with the chamber pressure.
At any instant it is the same at every point of every segment, because Machwave takes it from the chamber pressure alone through Saint Robert's law, with no erosive term (see [mass balance](mass_balance.md#solid-rocket-motor)).
A front that recedes at one rate everywhere sits at distance $w$ from the initial burning surface after a web $w$, whatever pressure history burned it.
The distance is solved once per segment and cached, and the simulation only converts time to web:

$$
w_{k+1} = w_k + r_k\, \Delta t
$$

where:

- $w_k$ is the web burned at time step $k$ [m]
- $r_k$ is the burn rate at the chamber pressure of time step $k$ [m/s]
- $\Delta t$ is the time step [s]

The solve computes, at every unmasked node, the distance $T$ from the initial burning surface.
$T$ is the solution of the eikonal equation with a unit burn rate:

$$
|\nabla T| = 1, \qquad T = 0 \text{ on the initial burning surface}
$$

(Sethian, 1999)

where:

- $T$ is the distance from the initial burning surface, which is the web burned when the front reaches the node [m]

Machwave solves it with scikit-fmm, with its default second-order stencil.
The fast marching method accepts nodes in order of increasing $T$.
Each node takes the root of the upwind update from its accepted neighbours, written here at first order:

$$
\left(\frac{T - T_x}{h}\right)^2 + \left(\frac{T - T_y}{h}\right)^2 = 1
$$

where:

- $T_x$, $T_y$ are the smaller accepted values of the two neighbours along each axis [m]
- $h$ is the node spacing [m]

In 1D, nodes at $-0.3$ and $+0.7$ node spacings march to $1.7$, $2.7$, and so on, so the wall stays at $0.3$ of the first cell.
A 0/1 map on the same nodes gives $0$, $1$, $2$, with the wall on the first node.
In 2D, with $T_x = T_y = h$, the update gives $T = (1 + 1/\sqrt{2}) h \approx 1.71 h$.

Port nodes keep a negative $T$, and the web thickness is the largest $T$ over the cross-section.

A segment with no unmasked node at or below zero has no burning surface in its cross-section, so it is an end burner.
Every node holds $L / n_\text{ends}$, the segment length over the number of exposed ends, so no front is traced and the grain regresses along its length only.
Its face area stays $A_{f,0}$ until the ends meet.

![Solve step](../assets/explanations/grain_regression/solve.svg)

## Burning Front and Burn Area

The burning front at web $w$ is the contour $T = w$.
Machwave traces it at 200 web levels evenly spaced from zero to the web thickness, on every grid:

$$
w_k = \frac{k}{N - 1}\, w_\text{max}, \qquad k = 0, 1, \dots, N - 1
$$

where:

- $w_k$ is the web burned at level $k$ [m]
- $N = 200$ is the number of web levels (dimensionless)
- $w_\text{max}$ is the web thickness [m]

The perimeter varies smoothly with web between events such as ports merging or casing contact.
A fixed number of levels resolves it in web, and the node spacing separately sets how well each front is traced.

Each contour is traced with marching squares, which interpolates $T$ linearly along each cell edge.
Before tracing, $T$ is continued past inhibited walls with its local slope, so a front crosses the wall instead of running along it.
Pieces of the contour on inhibited nodes are then dropped, and a front that crosses an inhibited casing is cut where it meets the casing.
The burning perimeter $P(w_k)$ is the length of what remains.

The burn area at each level is:

$$
A_b(w) = P(w)\, L(w) + n_\text{ends} \max\left(A_f(w), 0\right)
$$

where:

- $A_b$ is the burn area [m$^2$]
- $P$ is the burning perimeter [m]
- $L$ is the segment length after its exposed ends have regressed [m]
- $n_\text{ends}$ is the number of exposed end faces (dimensionless)
- $A_f$ is the face area [m$^2$]

Between web levels, the burn area and the face area are interpolated linearly.
Nothing is smoothed, because a filter spreads every sharp change over its window.
On the 2D pseudo-finocyl at 401 nodes, beyond one node spacing of casing contact, a 31-level filter left the perimeter the simulation read up to 8.1% off.
Read from the traced front, it is 0.73% off.
For the 5-point star of the figure above, the levels are 0.15 mm apart.

## Face Area

The face area is the propellant area of the cross-section.
A count of propellant nodes would change by whole cells and miss the cells the wall cuts.
Machwave integrates the perimeter instead, since each web increment $dw$ removes a strip of width $dw$ along it:

$$
A_f(w) = A_{f,0} - \int_0^w P(w')\, dw', \qquad A_{f,0} = \frac{\pi D^2}{4} - A_{p,0}
$$

where:

- $A_f$ is the face area [m$^2$]
- $A_{f,0}$ is the face area at ignition [m$^2$]
- $P$ is the burning perimeter [m]
- $w$ is the web burned [m]
- $D$ is the casing diameter [m]
- $A_{p,0}$ is the initial port area, the area enclosed by the port wall [m$^2$]

$A_{p,0}$ is the area of the zero contour of the clipped signed distance, from the shoelace formula.
The integral is a trapezoidal sum over the web levels.
The port area is $\pi D^2 / 4 - A_f$, and the propellant volume is $V = A_f L$.

The integral ties the propellant volume to the burn area.
With $dA_f / dw = -P$ and $dL / dw = -n_\text{ends}$:

$$
\frac{dV}{dw} = L \frac{dA_f}{dw} + A_f \frac{dL}{dw} = -\left(P L + n_\text{ends} A_f\right) = -A_b
$$

where:

- $V$ is the propellant volume of the segment [m$^3$]

The simulation takes the free chamber volume from $V$ and its rate of change from $r A_b$, so the two agree.

A circular port of radius $r_0 = 15.355$ mm in a casing of radius 50 mm shows the method:

| Quantity | Value |
| --- | --- |
| $A_{f,0} = \pi (R^2 - r_0^2)$ | 7113.27 mm$^2$ |
| $P(0) = 2 \pi r_0$ | 96.48 mm |
| $P(10\ \text{mm}) = 2 \pi (r_0 + 10\ \text{mm})$ | 159.31 mm |
| Trapezoid over one 10 mm step | 1278.94 mm$^2$ |
| $A_f(10\ \text{mm})$ from the sum | 5834.33 mm$^2$ |
| $A_f(10\ \text{mm}) = \pi (R^2 - (r_0 + 10\ \text{mm})^2)$ | 5834.33 mm$^2$ |

The perimeter of a circle grows linearly with web, so the trapezoid is exact for it.
For any shape, the face area error is the integral of the perimeter error.
The sum is not rescaled to reach zero at the web thickness, because the face area left there measures that error.

## 3D Segments

A 3D segment, such as a finocyl or conical grain, varies along its length.
Its grid adds an axial direction, with a spacing close to the radial one.
The cost grows with the cube of the node count, so 3D grids stay coarse.
The three steps are the same, with two differences:

- **Sign.** The geometry fills a 0/1 map, 1 in the propellant and 0 in the port. At these grids marching cubes cuts the sharp edges of the surface flat, so an exact signed distance measured no better on a finocyl with full-length fins. The burn area error before casing contact went from 3.8% to 3.5% at 101 nodes, and from 1.8% to 2.1% at 151 nodes.
- **Inhibit.** An exposed outer surface sets the layer of nodes inside the casing to 0. An exposed end face adds one port slice past the end, outside the segment.

The burn area is the area of the surface $T = w$, meshed with marching cubes at 80 web levels evenly spaced between zero and the web thickness (Lorensen & Cline, 1987).
Triangles outside the casing or on inhibited nodes are dropped.
The table is interpolated linearly, with no smoothing.
The propellant volume counts the nodes with $T > w$.

## Alternatives

| Choice | Alternative | Why not |
| --- | --- | --- |
| 2D signed distance from shape functions | Polygons from a geometry library | Adds a dependency, and a circle becomes 64 segments per quarter circle |
| Face area from the perimeter integral | Cut cells weighted by their propellant fraction | Slower and more code, and the face area does not follow from the burn area |
| Face area sum as computed | Sum rescaled to end at zero | Hides the perimeter error that the face area left at burnout shows |
| 0/1 seed in 3D | Exact signed distance | Measured no better at 101 and 151 nodes, and a mesh distance for STL grains adds two dependencies |

## Known Limits

Each limit comes from the fixed grid.
A finer grid shrinks it at a cost that grows with the square of the node count per axis in 2D and with its cube in 3D.

- **Narrow tips.** A star tip or a wagon wheel port corner narrower than a node spacing has no port node inside it, so it is cut off from the seed. These shapes trace short and converge from below. A 5-point star of point length 35 mm and point width 12 mm in a 100 mm casing traces 7.95% short at ignition on 100 nodes and 1.84% short on 400. This is why 2D segments default to 400 nodes and 3D segments to 100. Neither accepts fewer than 100.
- **Casing contact.** The instant the front reaches an inhibited casing is resolved to about one node spacing. On a 2D pseudo-finocyl at 400 nodes, the traced perimeter is up to 5.6% off within one node spacing of casing contact.
- **Inhibited port wall.** The nodes in an inhibited port are masked, so the solve ends at the last propellant node. The wall is located to a node, up to one node spacing from its true position.
- **Face area at the web thickness.** The perimeter falls to zero within the last web level, so the sum leaves 0.02% to 0.34% of $A_{f,0}$ for the built-in 2D geometries at 400 nodes. A rod enclosed by an inhibited port never burns, so its area stays in the table: 4.3% of $A_{f,0}$ for a 19.37 mm rod in a 40.71 mm tube bore.
- **Last cell in 3D.** The outer wall is resolved to the grid. For a tube with burning ends at 101 nodes, the burn area reads up to 61% low within the last cell before burnout.

## Summary

| Step | Input | Output | Stays discrete | Changes continuously |
| --- | --- | --- | --- | --- |
| Sign | Geometry parameters | Signed distance $\varphi$ at each node | Nodes | Wall position inside a cell |
| Inhibit | $\varphi$, casing radius, inhibited surfaces | Seed and mask | Masked nodes | Clipped wall position inside a cell |
| Solve | Seed | Distance $T$ at each node | Nodes | Front position inside a cell |
| Tables | $T$ | Burning perimeter and face area against web | Web levels | Front position along each cell edge |

## Implementation

| Step | Machwave |
| --- | --- |
| Sign, 2D | [`get_port_signed_distance`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_port_signed_distance], built from `machwave.core.signed_distance` |
| Sign, 3D | [`generate_initial_face_map`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.generate_initial_face_map] |
| Inhibit | [`get_seed`][machwave.models.grain.fmm.base.FMMGrainSegment.get_seed] |
| Solve | [`get_regression_map`][machwave.models.grain.fmm.base.FMMGrainSegment.get_regression_map] and [`get_web_thickness`][machwave.models.grain.fmm.base.FMMGrainSegment.get_web_thickness] |
| Burning front, 2D | [`get_contours`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_contours] and [`get_core_perimeter`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_core_perimeter] |
| Initial port area, 2D | [`get_initial_port_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_initial_port_area] |
| Burn area and face area tables, 2D | [`get_burn_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_burn_area], [`get_face_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_face_area] and [`get_port_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_port_area] |
| Burn area and volume, 3D | [`get_burn_area_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_burn_area_interpolator] and [`get_volume_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_volume_interpolator] |

[`FMMGrainSegment2D`][machwave.models.grain.fmm._2d.FMMGrainSegment2D] and [`FMMGrainSegment3D`][machwave.models.grain.fmm._3d.FMMGrainSegment3D] share the solve in [`FMMGrainSegment`][machwave.models.grain.fmm.base.FMMGrainSegment].
They are listed in the [`models.grain.fmm` reference](../api/models/grain/fmm.md).
The fast marching method and marching squares and cubes need the `fmm` extra (`pip install machwave[fmm]`).

# References

1. Sethian, J. A. (1999). *Level Set Methods and Fast Marching Methods* (2nd ed.). Cambridge University Press.
2. Osher, S., & Fedkiw, R. (2003). *Level Set Methods and Dynamic Implicit Surfaces*. Springer. Ch. 2.
3. Lorensen, W. E., & Cline, H. E. (1987). *Marching Cubes: A High Resolution 3D Surface Construction Algorithm*. ACM SIGGRAPH Computer Graphics, 21(4), 163-169.

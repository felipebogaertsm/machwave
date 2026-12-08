# Grain Regression

The thrust of a solid motor depends on how much propellant surface is burning.
The burning surface recedes along its local normal (Piobert's law), so its shape after a web $w$ has burned is the set of points at distance $w$ from the initial burning surface.
Regression analysis gives the burn area, the port area and the propellant volume as functions of web burned.

![Animated grain regression](../assets/explanations/grain_regression/regression_animation.svg)

A BATES grain has these functions in closed form.
Every other geometry in Machwave is regressed with the fast marching method, which computes the distance from the initial burning surface to every node of a grid (Sethian, 1999).

![Port geometries regressing](../assets/explanations/grain_regression/geometry_animations.svg)

A 2D segment has one cross-section along its length, so the distance is solved on a square grid of nodes over that cross-section.
The regression runs in three steps, in this order:

1. **Sign.** The geometry describes its port wall as a signed distance.
2. **Inhibit.** Inhibited surfaces are removed from that field, and the port is clipped at the casing. The result is the seed.
3. **Solve.** The fast marching method computes the distance from the initial burning surface, the zero level of the seed, over the whole cross-section.

The burn area and face area tables are then read from the solved distance.

| Step | Input | Output | Stays discrete | Changes continuously |
| --- | --- | --- | --- | --- |
| Sign | Geometry parameters | Signed distance $\varphi$ at each node | Nodes | Wall position inside a cell |
| Inhibit | $\varphi$, casing radius, inhibited surfaces | Seed and mask | Masked nodes | Clipped wall position inside a cell |
| Solve | Seed | Distance $T$ at each node | Nodes | Front position inside a cell |
| Tables | $T$ | Burning perimeter and face area against web | Web levels | Front position along each cell edge |

## Sign

A 2D geometry returns the signed distance $\varphi$ to its port wall at every node.
It is negative in the port, positive in the propellant, and close to the true distance within one node spacing of the wall.
Circles, line segments, polygons and annular sectors have exact signed distances, and a port made of several shapes is their union, the minimum of their fields.

The fast marching method starts from the nodes next to the zero level of the seed.
On an edge between a port node $i$ and a propellant node $j$, it places the wall where the linear interpolation of $\varphi$ crosses zero:

$$
\theta = \frac{\varphi_i}{\varphi_i - \varphi_j}
$$

where:

- $\theta$ is the position of the wall along the edge, as a fraction of the node spacing from node $i$ (dimensionless)
- $\varphi_i$ is the signed distance at the port node [m]
- $\varphi_j$ is the signed distance at the propellant node [m]

Nodes at $\varphi_i = -0.3$ and $\varphi_j = +0.7$ node spacings put the wall at $\theta = 0.3$ of the cell.
A 0/1 map, with 0 in the port and 1 in the propellant, gives the same edge $\varphi_i = 0$ and $\varphi_j = 1$, so $\theta = 0$ and the wall lies on node $i$.
The wall from a 0/1 map is a staircase through the port nodes, with its corners cut diagonally.
For a circular port of 30.71 mm on 400 nodes, that staircase traces 100.75 mm at ignition against 96.48 mm exact, and the signed distance traces 96.49 mm.

![Sign step](../assets/explanations/grain_regression/sign.svg)

## Inhibit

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

The nodes stay fixed.
What the signed distance changes is the position of the front between them.
Port nodes keep a negative $T$, and the web thickness is the largest $T$ over the cross-section.

A segment with no unmasked node at or below zero has no burning surface in its cross-section.
It is an end burner.
Every node holds $L / n_\text{ends}$, the segment length over the number of exposed ends, so no front is traced and the grain regresses along its length only.
Its face area stays $A_{f,0}$ until the ends meet.

![Solve step](../assets/explanations/grain_regression/solve.svg)

## Web Table

The burning front at web $w$ is the contour $T = w$.
Machwave traces it at 200 web levels evenly spaced from zero to the web thickness, on every grid:

$$
w_k = \frac{k}{N - 1}\, w_\text{max}, \qquad k = 0, 1, \dots, N - 1
$$

where:

- $w_k$ is the web burned at level $k$ [m]
- $N = 200$ is the number of web levels (dimensionless)
- $w_\text{max}$ is the web thickness [m]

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
No smoothing is applied.
For the 5-point star of the figure above, the levels are 0.15 mm apart.

## Face Area

The face area is the propellant area of the cross-section.
Each web increment $dw$ removes a strip of width $dw$ along the burning perimeter, so:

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
The port area is $\pi D^2 / 4 - A_f$, and the propellant volume is $A_f L$.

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
Nothing rescales the sum to reach zero at the web thickness.

## 3D Segments

A 3D segment, such as a finocyl or conical grain, varies along its length.
Its grid adds an axial direction, sliced so the spacing along the axis is close to the radial spacing, and scikit-fmm takes a separate spacing per axis.
The three steps are the same, with two differences:

- **Sign.** The geometry fills a 0/1 map, 1 in the propellant and 0 in the port. An exact signed distance measured no better on a finocyl with full-length fins. The burn area error before casing contact went from 3.8% to 3.5% at 101 nodes, and from 1.8% to 2.1% at 151 nodes.
- **Inhibit.** An exposed outer surface sets the layer of nodes inside the casing to 0. An exposed end face adds one port slice past the end, outside the segment.

The burn area is the area of the surface $T = w$, meshed with marching cubes at 80 web levels evenly spaced between zero and the web thickness (Lorensen & Cline, 1987).
Triangles outside the casing or on inhibited nodes are dropped.
The table is interpolated linearly, with no smoothing.
The propellant volume counts the nodes with $T > w$.

## Known Limits

The regression is exact only up to the node spacing $h$:

- **Narrow tips.** A star tip or a wagon wheel port corner narrower than a node spacing has no port node inside it, so it is cut off from the seed. These shapes trace short and converge from below. A 5-point star of point length 35 mm and point width 12 mm in a 100 mm casing traces 7.95% short at ignition on 100 nodes and 1.84% short on 400. This is why 2D segments default to 400 nodes and 3D segments to 100. Neither accepts fewer than 100.
- **Casing contact.** The instant the front reaches an inhibited casing is resolved to about one node spacing. On a 2D pseudo-finocyl at 400 nodes, the traced perimeter is up to 5.6% off within one node spacing of casing contact, and up to 1.1% off beyond it.
- **Inhibited port wall.** The nodes in an inhibited port are masked, so the solve ends at the last propellant node. The wall is located to a node, up to one node spacing from its true position.
- **Face area at the web thickness.** The perimeter falls to zero within the last web level, so the trapezoidal sum leaves a small face area at burnout: 0.02% to 0.34% of $A_{f,0}$ for the built-in 2D geometries at 400 nodes. A rod enclosed by an inhibited port never burns, so its area stays in the table: 4.3% of $A_{f,0}$ for a 19.37 mm rod in a 40.71 mm tube bore.
- **Last cell in 3D.** The outer wall is resolved to the grid. For a tube with burning ends at 101 nodes, the burn area reads up to 61% low within the last cell before burnout and keeps some area for 0.5 mm of web past it.

## Implementation

| Step | Machwave |
| --- | --- |
| Sign, 2D | [`get_port_signed_distance`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_port_signed_distance], built from `machwave.core.signed_distance` |
| Sign, 3D | [`generate_initial_face_map`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.generate_initial_face_map] |
| Inhibit | [`get_seed`][machwave.models.grain.fmm.base.FMMGrainSegment.get_seed] |
| Solve | [`get_regression_map`][machwave.models.grain.fmm.base.FMMGrainSegment.get_regression_map] and [`get_web_thickness`][machwave.models.grain.fmm.base.FMMGrainSegment.get_web_thickness] |
| Burning front, 2D | [`get_contours`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_contours] and [`get_core_perimeter`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_core_perimeter] |
| Initial port area, 2D | [`get_initial_port_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_initial_port_area] |
| Web table, 2D | [`get_burn_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_burn_area], [`get_face_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_face_area] and [`get_port_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_port_area] |
| Burn area and volume, 3D | [`get_burn_area_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_burn_area_interpolator] and [`get_volume_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_volume_interpolator] |

[`FMMGrainSegment2D`][machwave.models.grain.fmm._2d.FMMGrainSegment2D] and [`FMMGrainSegment3D`][machwave.models.grain.fmm._3d.FMMGrainSegment3D] share the solve in [`FMMGrainSegment`][machwave.models.grain.fmm.base.FMMGrainSegment].
The fast marching method and marching squares and cubes need the `fmm` extra (`pip install machwave[fmm]`).

# References

1. Sethian, J. A. (1999). *Level Set Methods and Fast Marching Methods* (2nd ed.). Cambridge University Press.
2. Osher, S., & Fedkiw, R. (2003). *Level Set Methods and Dynamic Implicit Surfaces*. Springer. Ch. 2.
3. Lorensen, W. E., & Cline, H. E. (1987). *Marching Cubes: A High Resolution 3D Surface Construction Algorithm*. ACM SIGGRAPH Computer Graphics, 21(4), 163-169.

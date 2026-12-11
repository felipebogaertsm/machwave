# Grain Regression

At every time step the [simulation loop](simulation_loop.md) reads the burn area and the propellant volume of each grain segment at the current web burned.
They set the mass generation rate and the free chamber volume of the [mass balance](mass_balance.md#solid-rocket-motor).
The port area gives the mass flux in the results.
Regression analysis computes these three as functions of web burned.

![Animated grain regression](../assets/explanations/grain_regression/regression_animation.svg)

Machwave has two kinds of regression analysis.

Closed form:

- [BATES][machwave.models.grain.geometries.bates.BatesSegment]

Numerical:

- [Star][machwave.models.grain.geometries.star.StarGrainSegment] (2D)
- [Wagon wheel][machwave.models.grain.geometries.wagon_wheel.WagonWheelGrainSegment] (2D)
- [Multi-port][machwave.models.grain.geometries.multi_port.MultiPortGrainSegment] (2D)
- [D grain][machwave.models.grain.geometries.d_grain.DGrainSegment] (2D)
- [Rod-and-tube][machwave.models.grain.geometries.rod_and_tube.RodAndTubeGrainSegment] (2D)
- [Conical][machwave.models.grain.geometries.conical.ConicalGrainSegment] (3D)
- [Finocyl][machwave.models.grain.geometries.finocyl.FinocylGrainSegment] (3D)
- [Any geometry through STL import][machwave.models.grain.fmm.stl.FMMSTLGrainSegment] (3D)

![Port geometries regressing](../assets/explanations/grain_regression/geometry_animations.svg)

Both kinds rest on the same model of how a grain burns.
The burning surface recedes along its local normal, at the same rate everywhere at a given instant (Piobert's law; Sutton & Biblarz 2001, Ch. 11).
After a web $w$ has burned, the burning surface is therefore the set of points at distance $w$ from the initial burning surface, measured through the propellant.
The whole problem is finding that offset surface and measuring it.
A closed form writes it as a formula in $w$.
The numerical kind computes it on a grid.

The assumptions behind both kinds are:

- The burn rate is uniform over the burning surface at any instant, so there is no erosive burning and no pressure drop along the port.
- Every exposed surface ignites at the same instant.
- The propellant is homogeneous, so the burn rate has no preferred direction.
- An inhibited surface never burns.

## Closed Form

Closed form means the regression is a formula.
The burn area, the port area and the propellant volume are written as analytical functions of the web burned, and evaluating them at any $w$ costs a few arithmetic operations.
There is no grid, no solver and no discretization error.

A geometry has a closed form when its offset surface can be written down for every web.
That takes two functions of $w$ for a segment with a uniform cross-section, the burning perimeter $P(w)$ and the face area $A_f(w)$.
Everything else follows from them:

$$
A_b(w) = P(w)\, L(w) + n_\text{ends}\, A_f(w), \qquad V(w) = A_f(w)\, L(w), \qquad L(w) = L_0 - n_\text{ends}\, w
$$

where:

- $A_b$ is the burn area [m$^2$]
- $P$ is the burning perimeter of the cross-section [m]
- $A_f$ is the face area, the propellant area of the cross-section [m$^2$]
- $V$ is the propellant volume of the segment [m$^3$]
- $L$ is the segment length [m]
- $L_0$ is the initial segment length [m]
- $n_\text{ends}$ is the number of exposed end faces (dimensionless)
- $w$ is the web burned [m]

The two functions are tied together, because each web increment burns a strip of width $dw$ along the perimeter:

$$
\frac{dA_f}{dw} = -P(w)
$$

With $dL/dw = -n_\text{ends}$, the volume and the burn area are then consistent at every web:

$$
\frac{dV}{dw} = L \frac{dA_f}{dw} + A_f \frac{dL}{dw} = -\left(P L + n_\text{ends} A_f\right) = -A_b
$$

Many classical geometries have such formulas.
A tube and an end burner are the simplest.
A star has one too, written phase by phase, with a different expression before and after the star points burn out (NASA SP-8076, 1972).

Implemented in [`GrainSegment2D`][machwave.models.grain.base.GrainSegment2D], which builds the burn area and the volume from the port wall area and face area formulas of a geometry.

## Closed Form of a BATES Segment

BATES is the geometry Machwave computes in closed form.
It is a hollow cylinder that burns on its port and on both end faces, with the outer surface inhibited by the casing.
The port stays a cylinder as it burns, and each end face stays a flat annulus.
The edge where the port meets an end face is a convex corner of propellant, so the two fronts meet in a sharp edge and no fillet grows there.
The burning surface is then exactly a cylinder and two annuli at every web, with $P(w) = \pi\, d(w)$.

### Geometry Against Web

The port grows by one web on each side, and each burning end shortens the segment by one web:

$$
d(w) = d_0 + 2w, \qquad L(w) = L_0 - n_\text{ends}\, w
$$

where:

- $d$ is the port diameter [m]
- $d_0$ is the initial port diameter [m]
- $n_\text{ends} = 2$ for a BATES segment

The face area, the port area and the propellant volume follow from the two:

$$
A_f(w) = \frac{\pi}{4}\left(D^2 - d(w)^2\right), \qquad A_p(w) = \frac{\pi}{4}\, d(w)^2, \qquad V(w) = A_f(w)\, L(w)
$$

where:

- $A_p$ is the port area [m$^2$]
- $D$ is the outer diameter of the segment [m]

Implemented in [`get_face_area`][machwave.models.grain.geometries.bates.BatesSegment.get_face_area], [`get_port_area`][machwave.models.grain.geometries.bates.BatesSegment.get_port_area] and [`get_volume`][machwave.models.grain.base.GrainSegment2D.get_volume].

### Burn Area

The burn area is the port wall plus the two end faces:

$$
A_b(w) = \pi\, d(w)\, L(w) + n_\text{ends}\, A_f(w)
$$

Here $dA_f/dw = -\pi d$, which is minus the perimeter, as the general form requires.

Implemented in [`get_burn_area`][machwave.models.grain.base.GrainSegment2D.get_burn_area].

### Web Thickness

The segment burns out when the port reaches the casing or when the two end faces meet, whichever comes first:

$$
w_\text{max} = \min\left(\frac{D - d_0}{2},\ \frac{L_0}{n_\text{ends}}\right)
$$

where:

- $w_\text{max}$ is the web thickness [m]

The first term governs any segment longer than $D - d_0$.
Past the web thickness the burn area and the volume are zero.
At a radial burnout the burn area drops from $\pi D\, L(w_\text{max})$ to zero in one step, because the whole port wall reaches the casing at the same instant.

Implemented in [`get_web_thickness`][machwave.models.grain.geometries.bates.BatesSegment.get_web_thickness].

### Neutrality

The port wall grows as the port opens up, and the end faces shrink.
A BATES segment is popular because the two nearly cancel.
Expanding the burn area with $n_\text{ends} = 2$ gives a parabola in web:

$$
A_b(w) = A_b(0) + 2\pi \left(L_0 - 2 d_0\right) w - 6\pi\, w^2
$$

The parabola opens downward, so the burn area rises, peaks and falls.
The peak is at:

$$
w^* = \frac{L_0 - 2 d_0}{6}
$$

where:

- $w^*$ is the web burned at the largest burn area [m]

Where the peak falls against the web thickness sets the shape of the thrust curve (Sutton & Biblarz 2001, Ch. 11):

| Length | Peak | Burn area |
| --- | --- | --- |
| $L_0 \le 2 d_0$ | At or before ignition | Regressive, falls throughout |
| $L_0 = \tfrac{1}{2}\left(3D + d_0\right)$ | At half the web thickness | Closest to neutral, with equal burn area at ignition and at burnout |
| $L_0 \ge 3D - d_0$ | At or after burnout | Progressive, rises throughout |

The middle row is the usual design point (Nakka).
It comes from $w^* = w_\text{max}/2$, which makes the parabola symmetric over the burn.
The burn area then peaks above its initial value by:

$$
A_b(w^*) - A_b(0) = \frac{3\pi}{8}\left(D - d_0\right)^2
$$

A segment with a 100 mm outer diameter and a 40 mm port shows the numbers.
Its web thickness is 30 mm and its neutral length is 170 mm:

| Web burned | Port diameter | Length | Port wall | Two end faces | Burn area |
| --- | --- | --- | --- | --- | --- |
| 0 mm | 40 mm | 170 mm | 21 363 mm$^2$ | 13 195 mm$^2$ | 34 558 mm$^2$ |
| 15 mm | 70 mm | 140 mm | 30 788 mm$^2$ | 8 011 mm$^2$ | 38 799 mm$^2$ |
| 30 mm | 100 mm | 110 mm | 34 558 mm$^2$ | 0 mm$^2$ | 34 558 mm$^2$ |

The burn area varies by 12.3% over the burn, and the chamber pressure follows it.

![Burn area of a BATES segment against web](../assets/explanations/grain_regression/closed_form.svg)

Implemented in [`get_optimal_length`][machwave.models.grain.geometries.bates.BatesSegment.get_optimal_length].

### Mass Properties

The segment stays a hollow cylinder, so its mass properties are those of one.
Both ends regress at the same rate, so the center of gravity stays at mid-length.
The inertia tensor about the center of gravity is diagonal:

$$
I_{xx} = \frac{m}{2}\left(r_i^2 + r_o^2\right), \qquad I_{yy} = I_{zz} = m \left(\frac{r_i^2 + r_o^2}{4} + \frac{L^2}{12}\right)
$$

where:

- $I_{xx}$ is the moment of inertia about the motor axis [kg m$^2$]
- $I_{yy}$, $I_{zz}$ are the moments of inertia about the two transverse axes [kg m$^2$]
- $m$ is the propellant mass of the segment at the current web [kg]
- $r_i = d/2$ is the port radius [m]
- $r_o = D/2$ is the outer radius [m]

Implemented in [`get_center_of_gravity`][machwave.models.grain.geometries.bates.BatesSegment.get_center_of_gravity] and [`get_moment_of_inertia`][machwave.models.grain.geometries.bates.BatesSegment.get_moment_of_inertia].

## Geometries Without a Closed Form in Machwave

Machwave computes every geometry other than BATES numerically, including those that have classical formulas.
The formulas of a star change at each phase of the burn, and they change again for each combination of inhibited surfaces.
A wagon wheel adds merging ports, and a D grain slot runs into the casing.
The numerical method handles all of them with one procedure, at the cost of a grid.
A 3D grain or a grain imported from an STL mesh has no formula at all.

On a 30.71 mm circular port, where the two kinds can be compared, the numerical method traces the initial perimeter as 96.49 mm against 96.48 mm exact.

## Numerical

Think of every point in the propellant as holding one number: the web burned when the flame gets there.
That number is the distance from the point to the initial burning surface.
Once it is known everywhere, the burning front at web $w$ is just the set of points holding $w$.
The fast marching method computes that distance at every node of a grid (Sethian, 1999).

The distance is defined everywhere, whatever the fronts do.
Two ports merging or a front reaching the casing are ordinary points of the field, so neither needs a special case.

A 2D segment has the same cross-section along its whole length, so the distance is solved once on a square grid over that cross-section.
The regression runs in three steps, in this order:

1. **Sign.** The geometry describes its port wall as a signed distance.
2. **Inhibit.** The port is clipped at the casing and the inhibited surfaces are applied. The result is the initial burning surface, as the zero level of a field.
3. **Solve.** The fast marching method computes the distance from the initial burning surface over the whole cross-section.

## Sign

The solver has to know where the port wall is, and the wall almost never passes through a grid node.
A signed distance solves this, because it tells the solver how far each node is from the wall and on which side.

A 2D geometry returns the signed distance $\varphi$ to its port wall at every node.
It is negative in the port and positive in the propellant.
It only has to be close to the true distance within one node spacing of the wall, because that is all the solver reads.
Circles, line segments, polygons and annular sectors have exact signed distances.
A port made of several shapes is their union, which is the minimum of their fields.

Take two neighbouring nodes, node $i$ in the port and node $j$ in the propellant.
The wall crosses the edge between them where $\varphi$, interpolated linearly, passes through zero:

$$
\theta = \frac{\varphi_i}{\varphi_i - \varphi_j}
$$

where:

- $\theta$ is the position of the wall along the edge, as a fraction of the node spacing from node $i$ (dimensionless)
- $\varphi_i$ is the signed distance at the port node [m]
- $\varphi_j$ is the signed distance at the propellant node [m]

With $\varphi_i = -0.3$ and $\varphi_j = +0.7$ node spacings, the wall sits at $\theta = 0.3$ of the cell.

A straight wall has a linear signed distance, so the interpolation places it exactly.
A curved wall converges at second order in the node spacing, so doubling the node count cuts the error by four.
The zero level of a circular port traces 0.026%, 0.0065%, 0.0016% and 0.0004% short at 101, 201, 401 and 801 nodes.
For a 30.71 mm port on 400 nodes, the solved front traces 96.49 mm at ignition against 96.48 mm exact.

![Sign step](../assets/explanations/grain_regression/sign.svg)

## Inhibit

Which surfaces burn is a property of the segment.
A geometry therefore returns only its port, and knows nothing about the casing or about inhibitors.
The segment applies the same four cases to every geometry, so a new geometry gets all of them for free.

The inhibit step turns the signed distance into two things, a field whose zero level is the initial burning surface, and a mask.
The solver starts from that field.
The mask marks the nodes that take no part in the solve.
For a casing of radius $R$, at a node of radius $r$, the cases are:

| Case | Field | Mask |
| --- | --- | --- |
| Always | $\max(\varphi, r - R)$ | |
| Outer surface exposed | $\min(\max(\varphi, r - R), R - r)$ | Outside the casing unmasked for the solve, masked again after it |
| Outer surface inhibited | | Outside the casing |
| Port inhibited | | Nodes with $\max(\varphi, r - R) < 0$ |

$r - R$ is the signed distance to the casing, negative inside it.
The maximum intersects the port with the casing disk, so a port that crosses the casing ends exactly on it.
The minimum with $R - r$ adds the outer surface to the initial burning surface.

A D grain shows why the clip matters, because its slot runs through the casing.
Take a node of the slot just outside the casing, at $r = 1.02 R$ with $\varphi = -0.20 R$.
Its field value is $\max(-0.20, 0.02) R = 0.02 R$.
The node now reads as propellant, and an inhibited outer surface masks it.
With the outer surface exposed, the same node holds $\min(0.02, -0.02) R = -0.02 R$, which puts it in the burning region.
A propellant node at $r = 0.5 R$ with $\varphi = 0.3 R$ keeps $0.3 R$ in every case.

![Inhibit step](../assets/explanations/grain_regression/inhibit.svg)

## Solve

The burn rate changes during the burn, because it follows the chamber pressure.
At any one instant, though, it is the same at every point of every segment.
Machwave takes it from the chamber pressure alone through Saint Robert's law, with no erosive term (see [mass balance](mass_balance.md#solid-rocket-motor)).
A front that moves at one rate everywhere sits at distance $w$ from the initial burning surface after a web $w$, whatever pressure history got it there.
So the geometry does not depend on the pressure history.
The distance is solved once per segment and cached, and the simulation only converts time to web:

$$
w_{k+1} = w_k + r_k\, \Delta t
$$

where:

- $w_k$ is the web burned at time step $k$ [m]
- $r_k$ is the burn rate at the chamber pressure of time step $k$ [m/s]
- $\Delta t$ is the time step [s]

The solve computes the distance $T$ from the initial burning surface at every unmasked node.
$T$ is the solution of the eikonal equation with a unit burn rate:

$$
|\nabla T| = 1, \qquad T = 0 \text{ on the initial burning surface}
$$

(Sethian, 1999)

where:

- $T$ is the distance from the initial burning surface, which is the web burned when the front reaches the node [m]

The equation says that $T$ grows by one meter per meter traveled away from the surface.
Machwave solves it with scikit-fmm, with its default second-order stencil.
The method works outward from the wall, like the flame does.
It accepts nodes in order of increasing $T$, and each new node is computed only from neighbours the front has already passed.
The update is written here at first order:

$$
\left(\frac{T - T_x}{h}\right)^2 + \left(\frac{T - T_y}{h}\right)^2 = 1
$$

where:

- $T_x$, $T_y$ are the smaller accepted values of the two neighbours along each axis [m]
- $h$ is the node spacing [m]

In 1D, nodes at $-0.3$ and $+0.7$ node spacings march to $1.7$, $2.7$, and so on, so the wall stays at $0.3$ of the first cell.
In 2D, a node whose two neighbours both hold $h$ gets $T = (1 + 1/\sqrt{2}) h \approx 1.71 h$.

Port nodes keep a negative $T$.
The web thickness is the largest $T$ over the cross-section.

An end burner is the one case with nothing to solve.
If no unmasked node is at or below zero, the cross-section has no burning surface.
Every node then holds $L / n_\text{ends}$, the segment length over the number of exposed ends, and the grain regresses along its length only.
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

Two resolutions are at work here, and they are independent.
The number of web levels sets how finely the burn is sampled in web.
The node spacing sets how accurately each front is traced.
The perimeter varies smoothly with web between events such as ports merging or casing contact, so 200 levels are enough on any grid.
For the 5-point star of the figure above, the levels are 0.15 mm apart.

Each contour is traced with marching squares, which interpolates $T$ linearly along each cell edge.
An inhibited wall needs one extra step.
Before tracing, $T$ is continued past the wall with its local slope, so a front crosses the wall instead of running along it.
The pieces of the contour on inhibited nodes are then dropped, and a front that crosses an inhibited casing is cut where it meets the casing.
The burning perimeter $P(w_k)$ is the length of what is left.

The burn area at each level is the general form above, with the traced perimeter:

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
Nothing is smoothed.
A filter spreads every sharp change over its window, and the sharp changes are real: they are where ports merge and where the front reaches the casing.
On the 2D pseudo-finocyl at 401 nodes, beyond one node spacing of casing contact, a 31-level filter left the perimeter the simulation read up to 8.1% off.
Read straight from the traced front, it is 0.73% off.

## Face Area

The face area is the propellant area of the cross-section.
Counting propellant nodes is the obvious way to get it, but the count moves in whole cells and misses the cells the wall cuts through.
Machwave integrates the perimeter instead.
Each web increment $dw$ burns a strip of width $dw$ along the perimeter, so the area lost is $P\, dw$:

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

$A_{p,0}$ is the area inside the zero contour of the clipped signed distance, from the shoelace formula.
The integral is a trapezoidal sum over the web levels.
The port area is $\pi D^2 / 4 - A_f$, and the propellant volume is $V = A_f L$.

Building the face area this way ties the propellant volume to the burn area, as in the closed form.
With $dA_f / dw = -P$ and $dL / dw = -n_\text{ends}$:

$$
\frac{dV}{dw} = L \frac{dA_f}{dw} + A_f \frac{dL}{dw} = -\left(P L + n_\text{ends} A_f\right) = -A_b
$$

where:

- $V$ is the propellant volume of the segment [m$^3$]

The simulation takes the free chamber volume from $V$ and its rate of change from $r A_b$, so the two always agree.

A circular port of radius $r_0 = 15.355$ mm in a casing of radius 50 mm shows the method on a case with a known answer:

| Quantity | Value |
| --- | --- |
| $A_{f,0} = \pi (R^2 - r_0^2)$ | 7113.27 mm$^2$ |
| $P(0) = 2 \pi r_0$ | 96.48 mm |
| $P(10\ \text{mm}) = 2 \pi (r_0 + 10\ \text{mm})$ | 159.31 mm |
| Trapezoid over one 10 mm step | 1278.94 mm$^2$ |
| $A_f(10\ \text{mm})$ from the sum | 5834.33 mm$^2$ |
| $A_f(10\ \text{mm}) = \pi (R^2 - (r_0 + 10\ \text{mm})^2)$ | 5834.33 mm$^2$ |

The perimeter of a circle grows linearly with web, so the trapezoid is exact for it.
For any other shape, the face area error is the integral of the perimeter error.
The sum should reach zero at the web thickness, and whatever is left there measures that error.
For that reason the sum is not rescaled to end at zero.

## 3D Segments

A 3D segment, such as a finocyl or a conical grain, changes along its length.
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

Each choice above had a serious alternative:

| Choice | Alternative | Why not |
| --- | --- | --- |
| 2D signed distance from shape functions | Polygons from a geometry library | Adds a dependency, and a circle becomes 64 segments per quarter circle |
| Face area from the perimeter integral | Cut cells weighted by their propellant fraction | Slower and more code, and the face area does not follow from the burn area |
| Face area sum as computed | Sum rescaled to end at zero | Hides the perimeter error that the face area left at burnout shows |
| 0/1 map in 3D | Exact signed distance | Measured no better at 101 and 151 nodes, and a mesh distance for STL grains adds two dependencies |

## Known Limits

Every limit below comes from the fixed grid.
A finer grid shrinks each one, at a cost that grows with the square of the node count per axis in 2D and with its cube in 3D.

- **Narrow tips.** A star tip or a wagon wheel port corner narrower than a node spacing has no port node inside it, so the initial burning surface misses it. These shapes trace short and converge from below. A 5-point star of point length 35 mm and point width 12 mm in a 100 mm casing traces 7.95% short at ignition on 100 nodes and 1.84% short on 400. This is why 2D segments default to 400 nodes and 3D segments to 100. Neither accepts fewer than 100.
- **Casing contact.** The instant the front reaches an inhibited casing is resolved to about one node spacing. On a 2D pseudo-finocyl at 400 nodes, the traced perimeter is up to 5.6% off within one node spacing of casing contact.
- **Inhibited port wall.** The nodes in an inhibited port are masked, so the solve ends at the last propellant node. The wall is located to a node, up to one node spacing from its true position.
- **Face area at the web thickness.** The perimeter falls to zero within the last web level, so the sum leaves 0.02% to 0.34% of $A_{f,0}$ for the built-in 2D geometries at 400 nodes. A rod enclosed by an inhibited port never burns, so its area stays in the table: 4.3% of $A_{f,0}$ for a 19.37 mm rod in a 40.71 mm tube bore.
- **Last cell in 3D.** The outer wall is resolved to the grid. For a tube with burning ends at 101 nodes, the burn area reads up to 61% low within the last cell before burnout.

## Summary of the Numerical Steps

| Step | Input | Output | Stays discrete | Changes continuously |
| --- | --- | --- | --- | --- |
| Sign | Geometry parameters | Signed distance $\varphi$ at each node | Nodes | Wall position inside a cell |
| Inhibit | $\varphi$, casing radius, inhibited surfaces | Initial burning surface and mask | Masked nodes | Clipped wall position inside a cell |
| Solve | Initial burning surface | Distance $T$ at each node | Nodes | Front position inside a cell |
| Tables | $T$ | Burning perimeter and face area against web | Web levels | Front position along each cell edge |

## Implementation

The closed form of a BATES segment is [`BatesSegment`][machwave.models.grain.geometries.bates.BatesSegment], on the burn area and volume of [`GrainSegment2D`][machwave.models.grain.base.GrainSegment2D].
It needs no grid and no extra.
The numerical steps are:

| Step | Machwave |
| --- | --- |
| Sign, 2D | [`get_port_signed_distance`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_port_signed_distance], built from `machwave.core.signed_distance` |
| Sign, 3D | [`generate_initial_face_map`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.generate_initial_face_map] |
| Inhibit | [`get_initial_burning_surface`][machwave.models.grain.fmm.base.FMMGrainSegment.get_initial_burning_surface] |
| Solve | [`get_regression_map`][machwave.models.grain.fmm.base.FMMGrainSegment.get_regression_map] and [`get_web_thickness`][machwave.models.grain.fmm.base.FMMGrainSegment.get_web_thickness] |
| Burning front, 2D | [`get_contours`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_contours] and [`get_core_perimeter`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_core_perimeter] |
| Initial port area, 2D | [`get_initial_port_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_initial_port_area] |
| Burn area and face area tables, 2D | [`get_burn_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_burn_area], [`get_face_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_face_area] and [`get_port_area`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_port_area] |
| Burn area and volume, 3D | [`get_burn_area_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_burn_area_interpolator] and [`get_volume_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_volume_interpolator] |

[`FMMGrainSegment2D`][machwave.models.grain.fmm._2d.FMMGrainSegment2D] and [`FMMGrainSegment3D`][machwave.models.grain.fmm._3d.FMMGrainSegment3D] share the solve in [`FMMGrainSegment`][machwave.models.grain.fmm.base.FMMGrainSegment].
They are listed in the [`models.grain.fmm` reference](../api/models/grain/fmm.md).
The fast marching method and marching squares and cubes need the `fmm` extra (`pip install machwave[fmm]`).

# References

1. Sutton, G. P., & Biblarz, O. (2001). *Rocket Propulsion Elements* (7th ed.). Wiley. Ch. 11.
2. Nakka, R. *Richard Nakka's Experimental Rocketry Web Site*. https://www.nakka-rocketry.net/th_grain.html
3. NASA (1972). *Solid Propellant Grain Design and Internal Ballistics*. NASA SP-8076.
4. Sethian, J. A. (1999). *Level Set Methods and Fast Marching Methods* (2nd ed.). Cambridge University Press.
5. Osher, S., & Fedkiw, R. (2003). *Level Set Methods and Dynamic Implicit Surfaces*. Springer. Ch. 2.
6. Lorensen, W. E., & Cline, H. E. (1987). *Marching Cubes: A High Resolution 3D Surface Construction Algorithm*. ACM SIGGRAPH Computer Graphics, 21(4), 163-169.

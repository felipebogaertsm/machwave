# Grain Regression

The thrust of a solid motor depends on how much propellant surface is burning.
The burning surface recedes normal to itself (Piobert's law), so its shape sets the burn area at each web distance.
Finding the burn area as a function of web distance is regression analysis.

![Animated grain regression](../assets/explanations/grain_regression/regression_animation.svg)

A BATES grain has a closed-form burn area.
Other geometries are solved numerically with the fast marching method.

![Complex port geometries regressing](../assets/explanations/grain_regression/geometry_animations.svg)

The fast marching method solves the Eikonal equation for the arrival time of a surface moving at unit speed.
In a grain, the arrival time is the web distance at which the burning surface reaches each point of the propellant.

A grain regresses in four steps:

| Step | What it does |
|---|---|
| Sign | The geometry returns the port wall distance |
| Inhibit | The port is clipped at the casing and the inhibited surfaces are applied |
| Solve | The fast marching method gives the regression map, or the end burner case sets it |
| Tables | The burn area and the face area are read at fixed web levels |

The same steps hold in 2D and 3D.
[3D Segments](#3d-segments) lists what differs.

## Grid

The cross-section is sampled on a square grid of nodes spanning the outer diameter.
Lengths are fractions of the outer radius, so the casing is the circle $r = 1$.
The grid resolution sets the nodes per axis.
2D segments default to 800 nodes and 3D segments to 100, with a floor of 100 for both.
A cell is the square between four neighbouring nodes, one node spacing wide.

The example below is a tube with a port radius of 0.4 on a 13-node grid, kept small to show each node.
Grey nodes lie on or outside the casing.

![Nodes inside and outside the casing](../assets/explanations/grain_regression/mask.svg)

## Sign

Each geometry describes its port only through the port wall distance $\varphi$, the signed distance from each node to the port wall:

$$
\varphi(\mathbf{x}) =
\begin{cases}
-d(\mathbf{x}, \Gamma) & \text{in the port} \\
+d(\mathbf{x}, \Gamma) & \text{in the propellant}
\end{cases}
$$

where:

- $\varphi$ is the port wall distance [fraction of the outer radius]
- $\mathbf{x}$ is the node position [fraction of the outer radius]
- $\Gamma$ is the port wall
- $d$ is the Euclidean distance to the nearest point of $\Gamma$ [fraction of the outer radius]

Ports are built from exact distances to circles, polygons, annular sectors and solids of revolution.
Several ports are joined with their pointwise minimum, $\varphi = \min(\varphi_1, \varphi_2, \dots)$.
The minimum is exact in the propellant, where the solve reads it.
A finocyl fin is a slab intersected with its depth section through the pointwise maximum, which is exact on the port wall and slightly low just outside the fin corners.
The tube in the example has $\varphi = r - 0.4$.

![Port wall distance of the tube, negative in the port](../assets/explanations/grain_regression/port_wall_distance.svg)

*Red is negative (port) and blue positive (propellant). The black line is $\varphi = 0$.*

The port wall lies between two nodes whose port wall distances have opposite signs.
Along the grid line, it sits where the linear interpolation of $\varphi$ crosses zero:

$$
x_w = x_i + (x_{i+1} - x_i)\,\frac{\varphi_i}{\varphi_i - \varphi_{i+1}}
$$

where:

- $x_w$ is the port wall position [fraction of the outer radius]
- $x_i$, $x_{i+1}$ are the positions of the two nodes [fraction of the outer radius]
- $\varphi_i$, $\varphi_{i+1}$ are their port wall distances [fraction of the outer radius]

On the middle row of the example, the node at $x = -0.500$ has $\varphi = +0.100$ and the node at $x = -0.333$ has $\varphi = -0.067$.
The port wall lands at $x_w = -0.400$, the exact port radius.
A map that only marks each node as port or propellant places the wall on a node, up to one node spacing (0.167) away.

![One cell of the example, with the port wall between two nodes](../assets/explanations/grain_regression/one_cell.svg)

## Inhibit

The port is first clipped at the casing, so it cannot start outside the grain:

$$
\varphi_c = \max(\varphi,\; r - 1)
$$

where:

- $\varphi_c$ is the clipped port wall distance [fraction of the outer radius]
- $r$ is the node radius [fraction of the outer radius]

The inhibited surfaces then set the field the solve starts from and the nodes it skips:

| Case | Field | Masked nodes |
|---|---|---|
| Outer surface inhibited (default) | $\varphi_c$, and $\varphi$ on the casing and in the port within one node spacing past it | Outside the casing, except the nodes kept with $\varphi$ |
| Outer surface exposed | $\min(\varphi_c,\; 1 - r)$ | None during the solve, outside the casing after it |
| Port wall inhibited | Unchanged | Nodes where the field is zero or negative |

The nodes kept past an inhibited casing let a port wall that meets the casing at a shallow angle reach it.
The initial burning surface is where the field is zero on unmasked nodes.
In 2D, the end faces regress by shortening the grain, so they need no field.

![Field after the inhibit step, with the initial burning surface](../assets/explanations/grain_regression/masked_face.svg)

*Orange nodes have a negative field. Grey nodes are masked.*

## Solve

The regression map $T$ is the distance from the initial burning surface to each node, the solution of the Eikonal equation for a surface moving at unit speed (Sethian, 1999):

$$
|\nabla T| = 1, \qquad T = 0 \text{ on the initial burning surface}
$$

where:

- $T$ is the regression map [fraction of the outer radius]

The fast marching method solves it in one sweep from the initial burning surface outward.
It is signed like the port wall distance, negative in the port.
In 2D, within one node spacing of the initial burning surface, the field from the inhibit step is kept, because it is exact there and the upwind solve is first-order.

The grain at a web distance $w$ is the set of nodes with $T > w$.
The web thickness is the largest value of $T$, 0.58 of the outer radius in the example against an exact 0.60.

A cross-section with no burning surface is an end burner.
Its regression map is set to the grain length divided by the number of exposed end faces, so the grain burns along its length.

![Regression map with the burning surface at four web distances](../assets/explanations/grain_regression/regression.svg)

*Darker nodes burn later. The lines are the burning surface at web distances of 0, 0.15, 0.30 and 0.45.*

## Tables

The 2D burn area and face area come from one pass over fixed web levels.
Web distances in this section are in meters.

$$
w_k = \frac{k}{N_w - 1}\, w_{max}, \qquad k = 0, 1, \dots, N_w - 1
$$

where:

- $w_k$ is the web level [m]
- $N_w$ is the web resolution, 400 by default in 2D (dimensionless)
- $w_{max}$ is the web thickness [m]

At each level the burning perimeter $P$ is traced on the regression map with marching squares.
Past an inhibited wall the map is extrapolated along its slope, so the burning surface crosses the wall and is cut there, instead of running along it.
The tables are used as traced, with no smoothing.

![Burning surface at six web levels of a 101-node tube](../assets/explanations/grain_regression/web_levels.svg)

The face area loses the burning perimeter integrated over the web:

$$
A_f(w) = A_{f,0} - \int_0^w P(w')\,dw'
$$

where:

- $A_f$ is the face area [m²]
- $A_{f,0}$ is the initial face area, the casing area minus the port area enclosed by $\varphi_c = 0$ [m²]
- $P$ is the burning perimeter [m]
- $w$ is the web distance [m]

The integral is a trapezoidal sum over the web levels.
It does not end exactly at zero at the web thickness, and a negative face area reads as zero.

The burn area adds the exposed end faces to the burning perimeter times the grain length:

$$
A_b(w) = P(w)\,L(w) + n_e\,A_f(w), \qquad L(w) = L_0 - n_e\,w
$$

where:

- $A_b$ is the burn area [m²]
- $L$ is the grain length [m]
- $L_0$ is the initial grain length [m]
- $n_e$ is the number of exposed end faces (dimensionless)

The port area is the casing area minus the face area, and the volume is $L\,A_f$.
Between web levels, both tables are interpolated linearly.

## 3D Segments

3D segments add an axial axis split into slices and run the same steps on the full volume.
The axial node spacing differs from the radial one, so the solve takes one spacing per axis.

| Part | 2D | 3D |
|---|---|---|
| Sign | Plane distances | Revolution distance for the conical grain, fin slabs for the finocyl |
| End faces | The grain length shrinks | A void slice past each exposed end face |
| Burn area | Marching squares perimeter times length | Marching cubes surface area |
| Web levels | 400, from 0 to $w_{max}$ | 200 interior levels, end values held |
| Volume | Length times face area | Solid nodes counted above each web level |
| Port area | Casing area minus face area | Solid nodes counted in one slice |

### Revolution Distance

The nearest point of a surface of revolution lies in the same meridian half-plane.
The port wall distance of the conical grain is the signed distance to its meridian section, a trapezoid, evaluated at $\rho = \sqrt{x^2 + y^2}$.
The section is mirrored about the axis, so the axis is not read as a wall.
The port runs one slice past each end face, so no end face reads as a port wall.

![Port wall distance on a meridian plane of a conical grain](../assets/explanations/grain_regression/conical_meridian.svg)

*Aft end at the bottom. The dashed line is the axis.*

### End Faces

An end face burns only if there is void past it.
Each exposed end face gets a void slice outside the segment before the solve, so the end slices stay propellant.
An exposed end face therefore starts at the void slice center, half a slice outside the segment.
At an inhibited end face, marching cubes runs on the regression map repeated one slice past the end, and the surface is cut at the segment end, half a slice from the end slice center.

### Marching Cubes

The burn area at each web level is the area of the marching cubes surface of the regression map (Lorensen & Cline, 1987).
Triangles outside the casing or on an inhibited node are dropped.
The levels at zero and at the web thickness would mesh the initial field and the casing, so they hold the areas of their neighbouring levels.

## Known Limits

The burn area is least accurate in three places:

| Limit | Cause |
|---|---|
| Sharp tips narrower than a cell | A star point or fin edge narrower than one node spacing is rounded between nodes. Marching cubes also cuts sharp edges in 3D. |
| Casing contact | The burning perimeter drops when the burning surface reaches an inhibited casing. Within one node spacing of that web distance, the traced perimeter carries the error of the extrapolated map. The table spreads the drop over one web interval. |
| Last cell before 3D burnout | The last burning surface is smaller than a cell, so marching cubes resolves it with few triangles. The last interior level also holds its area up to the web thickness. |

## Implementation

| Step | Implemented in |
|---|---|
| Sign | [`get_port_wall_distance`][machwave.models.grain.fmm.base.FMMGrainSegment.get_port_wall_distance] in each geometry, from `machwave.core.signed_distance` |
| Inhibit | [`get_masked_face`][machwave.models.grain.fmm.base.FMMGrainSegment.get_masked_face] |
| Solve | [`get_regression_map`][machwave.models.grain.fmm.base.FMMGrainSegment.get_regression_map] |
| 2D tables | [`get_burn_area_interpolator`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_burn_area_interpolator] and [`get_face_area_interpolator`][machwave.models.grain.fmm._2d.FMMGrainSegment2D.get_face_area_interpolator] |
| 3D burn area | [`get_burn_area_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_burn_area_interpolator] |
| 3D volume | [`get_volume_interpolator`][machwave.models.grain.fmm._3d.FMMGrainSegment3D.get_volume_interpolator] |
| Revolution distance | `machwave.core.signed_distance.get_solid_of_revolution` |

The 2D segments are subclasses of [`FMMGrainSegment2D`][machwave.models.grain.fmm._2d.FMMGrainSegment2D] and the 3D segments of [`FMMGrainSegment3D`][machwave.models.grain.fmm._3d.FMMGrainSegment3D].
The fast marching method comes from `scikit-fmm` and marching squares and cubes from `scikit-image`, both in the `fmm` extra.

## References

1. Sethian, J. A. (1999). *Level Set Methods and Fast Marching Methods* (2nd ed.). Cambridge University Press.
2. Lorensen, W. E., & Cline, H. E. (1987). Marching Cubes: A High Resolution 3D Surface Construction Algorithm. *ACM SIGGRAPH Computer Graphics*, 21(4), 163-169.

# Machwave

Internal ballistics of solid motors and biliquid engines. This file defines the terms of
the grain regression.

## Language

**Port**:
The open channel through a grain, where the combustion gas flows.
_Avoid_: core cells, void cells, bore (except for a circular port)

**Port wall**:
The boundary between the port and the propellant.

**Casing**:
The circle of the grain outer diameter. The propellant outer surface lies on it.

**Port wall distance**:
The signed distance $`\varphi`$ from a grid node to the port wall, negative in the port
and positive in the propellant, in fractions of the outer radius.
A 2D geometry describes its port only through it.
_Avoid_: level set, seed, initial face map (for 2D segments)

**Initial burning surface**:
The surface that burns at ignition: the port wall, plus the outer surface when the casing
is exposed, minus the inhibited surfaces.
_Avoid_: seed, zero level set, front

**Inhibited surface**:
A grain surface that does not burn: the outer surface, the port wall (inner surface) or
an end face.

**Face map**:
A 3D grid of cells marked propellant or port, from which the 3D regression starts.
2D segments have none.

**Regression map**:
The distance from the initial burning surface to each grid node, solved by the fast
marching method. Thresholding it at a web distance gives the grain at that web distance.

**Web distance**:
How far the burning surface has receded into the propellant.

**Grid resolution**:
Grid nodes per axis of the cross-section, spanning the outer diameter.

## Regression steps

| Step | What it does | Where it lives |
|---|---|---|
| Sign | Returns the port wall distance | Each 2D geometry |
| Inhibit | Clips the port at the casing and applies the inhibited surfaces | `FMMGrainSegment` |
| Solve | Runs the fast marching method, or the end burner case | `FMMGrainSegment` |

3D segments start from a face map with their own inhibition, then share the solve step.

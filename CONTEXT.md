# Machwave

Simulation of chemical rocket propulsion from internal ballistics.
This glossary fixes the words used for grain regression.

## Language

### Grain regression

**Port wall**:
The propellant surface that bounds the port before ignition.
_Avoid_: Core wall, inner wall

**Initial burning surface**:
Every propellant surface that burns from ignition.
It is the port wall, plus the outer surface when the casing does not inhibit it.
_Avoid_: Initial face, ignition front, seed

**Port wall distance**:
A field that is negative in the port and positive in the propellant, and close to the true distance to the port wall within one cell of it.
`machwave.core.signed_distance` builds it, where it is called a signed distance.
_Avoid_: Seed, level set, distance map

**Face map**:
The 3D grid that marks each node as port or propellant, at ignition or at a web burned.
A 3D geometry fills it in place of a port wall distance.

**Sign**:
The first step of the regression, in which a geometry describes its port wall as a port wall distance.

**Inhibit**:
The second step of the regression, in which the port is clipped at the casing and the inhibited surfaces are applied, giving the initial burning surface.

**Solve**:
The third step of the regression, in which the distance from the initial burning surface is computed for the whole cross-section.
_Avoid_: March, propagate

**Web level**:
One value of web burned at which the burning front is traced.
_Avoid_: Iso level, web step

**Casing contact**:
The web burned at which the burning front first reaches the casing.
_Avoid_: Burn-through, wall contact

**2D pseudo-finocyl**:
A 2D cross-section shaped like a finocyl port, used as a study shape.
A finocyl is a 3D grain.
_Avoid_: 2D finocyl

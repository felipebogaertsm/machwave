# models.propellants.formulations

Ready-to-use propellant formulation instances loaded from bundled JSON files.

**Solid formulations** (in `formulations.solid`):
`KNDX`, `KNSB`, `KNSB_NAKKA`, `KNSU`, `KNER`, `RNX_57`, `RNX_71V`, `MIT_CHERRY_LIMEADE`

**Biliquid formulations** (in `formulations.biliquid`):
`LOX_LH2_6_0`

**Hybrid formulations** (in `formulations.hybrid`):
`N2O_HTPB`, with the nitrous oxide loaded at 288.15 K

You can also load custom formulations from JSON with `get_propellant_from_json(filepath)`.
The JSON schema expects `mixture_type`, `components` (with chemical formula, density, enthalpy, role, and optionally mass fractions), `properties`, and `burn_rate_map` (for solids).
A hybrid replaces `components` with `fluid_component` and `solid_components`, and adds the regression rate fields of `HybridPropellant` in SI units.

::: machwave.models.propellants.formulations

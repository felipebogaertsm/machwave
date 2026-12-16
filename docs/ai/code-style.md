# Code style

Python conventions for `machwave/` and `tests/` that `make check` (ruff and pyright)
does not enforce.

## Designing a change

- Solve the issue with the smallest change that fits the existing design, following the
  nearest existing pattern.
- Reuse before adding: an existing function before a new one, the standard library
  before a dependency, a dependency before new code. A new dependency goes in an
  optional extra unless the core needs it.
- No thin wrappers, no speculative parameters, no `utils` modules.
- A quantity that more than one consumer needs (mass properties, results) is owned by
  the core or a shared type, never by one consumer.

## Naming

- Names replace comments. Spell out meaning in domain terms: `chamber_pressure`,
  `isentropic_exponent`, `time_step`. Symbols go in the docstring, not the name.
- Do not abbreviate, including physics shorthand (`k`, `d_t`, `Isp`, `Kn`, `m_dot`).
  The only exceptions:
  - Python, NumPy and pytest names: `self`, `cls`, `args`, `kwargs`, `dtype`, fixtures.
  - The import aliases `np`, `npt` and `go`.
  - Tooling names: `env`, `venv`, `dev`, `docs`, `src`, `ci`, `os`, `sys`.
  - Proper names: CEA, CoolProp, NIST, JSON, CSV, URL, ID, API, `.eng`.
  - Unit symbols as suffixes (`pressure_psi`) and in conversion function names.
  - `rk4`, `ode`, `2d`, `3d`; `i`, `j` as short loop indices; `x`, `y`, `z` as
    coordinates; `min_` and `max_` prefixes.
- Older code still uses abbreviations such as `d_t` and `k_chamber`. Do not copy them
  into new code.
- Each layer names a concept in the terms of its own domain:
  - `machwave/models` and `machwave/simulation` use propulsion terms, as listed under
    "Words and numbers" in `docs/ai/writing.md`, never the numerical method that
    computes them.
  - A core module uses the terms of its own field. `core/compressible_flow/nozzle.py`,
    `core/mass_balance.py` and `core/performance.py` are gas dynamics, so chamber and
    nozzle belong there.
  - `core/solvers`, `core/signed_distance` and `core/geometric` carry no propulsion
    terms, so any caller can reuse them.

  | Concept | Core | Models and simulation |
  | --- | --- | --- |
  | Closed region of a cross-section | `signed_distance.get_circle` | `port`, `casing` |
  | Area of a circle | `geometric.get_circle_area` | `get_port_area` (BATES), `get_throat_area` (nozzle) |
  | Zero level the distance solve starts from | seed, boundary | initial burning surface |
  | Variables advanced in one integration step | `initial_values`, `compute_derivatives` | `chamber_pressure`, `web_distance` |

  Models call core with propulsion names, as in `get_port_area` of
  `machwave/models/grain/geometries/bates.py`:
  `geometric.get_circle_area(diameter=self.get_core_diameter(web_distance))`.
- Older grain code still names the fast marching method instead of the propulsion
  concept: `get_iso_contours`, `_get_contour_field`, `_compute_iso_surface_area`. Do
  not copy them into new code.
- Functions are verbs, attributes nouns, booleans predicates (`is_choked`).
- One word per concept across every motor type, results, plots and docs.
- No empty words (`data`, `info`, `value`, `obj`).
- Flags are keyword-only or enumerations. Constants are named, never bare numbers.

## Code

- Namespace imports (`import machwave.models.propellants as propellants`). Resolve a
  name clash with an alias, not a `from` import.
- Docstrings are a short usage guide: a one-line summary, at most one paragraph of two
  or three sentences with the modeling choices, then `Args`, `Returns` and `Raises`
  sections with SI units in brackets. The theory lives in the cited source and the
  evidence in the tests. `compute_chamber_pressure_mass_balance` in
  `machwave/core/mass_balance.py` shows the format. Its prose follows
  `docs/ai/writing.md`.
- A named constant or variable carries a reason before a comment does. Where the reason
  is not obvious and no name can carry it, the comment is a jotted note on the line
  above: one lowercase fragment, as above the constants of
  `machwave/core/solvers/rk4.py`. Older comments are full sentences or paragraphs.
- Never mention issue or pull request numbers in source, docstrings or tests.
- Raise specific exceptions whose message gives the quantity, its value and the allowed
  range. Warn with `stacklevel` set.
- Reports return text for the caller to print. `SimulationResult.report()` predates the
  rule and still prints.

## Module layout

1. Module docstring.
2. `from __future__` imports.
3. Module dunders such as `__all__`.
4. Imports, grouped standard library, third party, local. Ruff checks this part.
5. Module constants and globals.
6. Functions and classes.

- Constants go right after the imports, never between functions. The only exception is
  a constant built from a function or class defined in the same module, such as
  `_GENERATOR_REGISTRY` in `machwave/montecarlo/random.py`.
- An import that needs a name its package is still binding goes after an
  `# isort: split` comment that says why, as in `machwave/models/grain/__init__.py`.

# Issues and pull requests

The forms in `.github/ISSUE_TEMPLATE/` and `.github/PULL_REQUEST_TEMPLATE.md` give each
section, its skeleton and what goes in it. Read the form first. This file holds what a
form cannot say. Prose follows `docs/ai/writing.md`.

## Size

- A small change fills the opening list and Verification of a pull request, or the
  required section of an issue.
- A bug, or a change to a physical model, a solver, the simulation loop or the public
  API, fills every section that applies.

## Titles

- A title states the wrong or new behaviour in about 60 characters, starting at the
  subject: "Boundary layer loss uses time since ignition as the burn time".

## Across sections

- The opening is scannable alone: a reader who stops after it knows what changes and by
  how much.
- The body describes behaviour, what a user or caller observes. The diff already lists
  the files and functions, so a function is named only where a reader has to find it,
  as in a breaking change.
- Equations go in ```` ```math ```` blocks and inline math in `` $`...`$ ``, including
  inside table cells.

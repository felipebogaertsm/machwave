# Issues and pull requests

The forms in `.github/ISSUE_TEMPLATE/` and `.github/PULL_REQUEST_TEMPLATE.md` give each
section and what goes in it. This file holds what a form cannot say. Prose
follows `docs/ai/writing.md`.

## Titles

- A pull request title is a command that starts with a verb: Add, Create, Fix, Remove,
  Rename, Move, Update. It completes "Merging this will ...".
- A feature request or cleanup title follows the same rule, for the work to be done.
- A bug report title names the symptom and where it happens.
- A question title is a question.
- Every title is about 60 characters at most, in sentence case, with no final period.

| Kind | Bad | Good |
| --- | --- | --- |
| Pull request | Grain segments live in their own module | Create grain segments module |
| Pull request | 2D burn area and face area come from one unsmoothed pass | Remove smoothing from the 2D burn area |
| Pull request | Conical grains start from an exact port wall distance | Use exact port wall distance for conical grains |
| Feature request | Tank held at a setpoint by an ideal pressure regulator | Add an ideal pressure regulator |
| Cleanup | Grain base module is too large | Split the grain base module |
| Bug report | Wrong specific impulse | CEA returns 0 s frozen specific impulse for KNSU |
| Question | Simulation timestep as a pure state-space step | Should the simulation timestep be a pure function? |

## Bodies

- A pull request description is about 100 words. An issue is as short as the problem
  allows, and one or two sentences are enough for a cleanup.
- Use only the sections in the form, and delete the ones that do not apply.
- A pull request has no list of tests or passing checks, which the diff and CI already
  show. A check that could not run gets one line in the summary.
- The reasoning and the options stay in the issue. When an issue has several options,
  its Alternatives section is a table with the chosen one marked.
- A results table goes in a pull request only when one or two numbers in the summary
  cannot show a physics result.
- The body describes behaviour, what a user or caller observes. It carries no file
  lists or per-function changelogs, which the diff already gives. A function is named
  only where a reader has to find it, as in a breaking change.
- Equations go in ```` ```math ```` blocks and inline math in `` $`...`$ ``, never in
  code formatting. A table cell takes the inline form.

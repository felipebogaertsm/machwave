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

## Sections

Use only the sections in the form, in its order. The optional ones appear only when the
change needs them. An empty or "not applicable" section is deleted.

| Section | Include it when |
| --- | --- |
| Summary, Problem, Description | Always |
| Acceptance criteria | Always, in a feature request |
| Theory | An equation is added, corrected or needed to follow the text |
| Breaking changes | Code that worked before stops working |
| Alternatives | A real choice was made between options |
| References | An equation, value or method comes from a source |

## How to write each section

- **Summary:** what changes for a user, then why, in two to five short sentences. A
  reader who knows propulsion and has not seen the code understands it on first read.
  Give the one or two numbers that matter, each with its case and its unit.
- **Problem:** what is missing or wrong today and who it affects. No solution yet.
- **Acceptance criteria:** a checklist of observable results, each true or false. A
  physics result gives its value, tolerance and source. "Works correctly" is not one.
- **Theory:** the final equation in a math block, then one bullet per symbol with its
  unit. For a correction, give the old and the new form. No derivation, and no
  background a propulsion engineer already knows.
- **Breaking changes:** one bullet per break, with what stops working and what to do
  instead: "`smooth_savitzky_golay` is removed. Use `scipy.signal.savgol_filter`."
- **Alternatives:** one bullet per option, with the reason it was not chosen.
- **References:** author, title, year, and the equation, table or page number. No source
  that the text does not use.

## Length and format

- The Summary is under 100 words. An issue for a cleanup needs one or two sentences
  besides its acceptance criteria.
- Lists over tables. A table is only for a few numbers, with at most four columns and
  cells of a few words. A cell never holds a sentence.
- No list of tests, passing checks, files or functions, which the diff and CI already
  show. A check that could not run gets one line in the summary.
- The reasoning stays in the issue. The pull request does not repeat it.
- Block equations go in ```` ```math ```` blocks and inline math in `` $`...`$ ``, never
  in code formatting.

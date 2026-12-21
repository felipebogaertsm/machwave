# Issues and pull requests

The forms in `.github/ISSUE_TEMPLATE/` and `.github/PULL_REQUEST_TEMPLATE.md` give each
section and what goes in it. This file holds what a form cannot say. Prose
follows `docs/ai/writing.md`.

## Titles

- A title states the wrong or new behaviour in about 60 characters, starting at the
  subject: "Boundary layer loss uses time since ignition as the burn time".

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

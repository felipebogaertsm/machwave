# Issues and pull requests

The forms in `.github/ISSUE_TEMPLATE/` and `.github/PULL_REQUEST_TEMPLATE.md` give each
section and what goes in it, with a skeleton where the section has a fixed shape. This
file holds what a form cannot say. Prose follows `docs/ai/writing.md`.

## Titles

- A title states the wrong or new behaviour in about 60 characters, starting at the
  subject: "Boundary layer loss uses time since ignition as the burn time".

## Bodies

- The body describes behaviour, what a user or caller observes. It carries no file
  lists or per-function changelogs, which the diff already gives. A function is named
  only where a reader has to find it, as in a breaking change.
- Equations go in ```` ```math ```` blocks and inline math in `` $`...`$ ``, never in
  code formatting. A table cell takes the inline form.

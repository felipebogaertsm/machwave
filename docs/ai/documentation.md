# Documentation

How the user documentation in `docs/` is written. Prose follows `docs/ai/writing.md`.

## Pages

- `docs/explanations/` is for readers who know propulsion: concept and equations first,
  each equation with its source and number, an "Implemented in" link to the code as a
  mkdocstrings cross-reference, and `References` with editions at the end. No code
  listings. Array conventions and validation ranges belong to the docstrings.
  `docs/explanations/thrust.md` shows the format.
- An explanation page covers what Machwave does. Background its reader already knows,
  such as Piobert's law or BATES design, gets one sentence at most as a refresher.
- `docs/api/` has one page per module: a short paragraph, then `::: machwave.<module>`.
  The rest comes from the docstrings, so fix a docstring instead of repeating it on the
  page.
- Add every new page to `nav` in `mkdocs.yml`. A page left out of `nav` still builds,
  even with `--strict`, but readers cannot reach it.

## Keeping it current

- Docstrings and explanation pages change in the same change that alters the behaviour
  they describe.

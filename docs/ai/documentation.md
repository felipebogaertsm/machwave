# Documentation

How the user documentation in `docs/` is written. The Style section also applies to
issues and pull requests.

## Pages

- `docs/explanations/` is for readers who know propulsion: concept and equations first,
  each equation with its source and number, an "Implemented in" link to the code as a
  mkdocstrings cross-reference, and `References` with editions at the end. No code
  listings. Array conventions and validation ranges belong to the docstrings.
  `docs/explanations/thrust.md` shows the format.
- `docs/api/` has one page per module: a short paragraph, then `::: machwave.<module>`.
  The rest comes from the docstrings, so fix a docstring instead of repeating it on the
  page.
- Add every new page to `nav` in `mkdocs.yml`. A page left out of `nav` still builds,
  even with `--strict`, but readers cannot reach it.

## Style

- One sentence per line and one fact per sentence. Periods over semicolons, and over
  colons that join two clauses.
- Short, plain sentences in English. No rhetorical openers, "X, not Y" contrasts, heavy
  bolding or hedging.
- A grain geometry is not "analytical". BATES is computed in closed form and the others
  with the fast marching method, as an implementation choice.

## Keeping it current

- Docstrings and explanation pages change in the same change that alters the behaviour
  they describe.

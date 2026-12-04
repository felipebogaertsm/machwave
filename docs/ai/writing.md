# Writing

Text in this repository is scannable. A reader gets the point from labels, tables and
equations before reading a sentence. This covers docstrings, issues, pull requests and
the pages in `docs/`.

## Scannable structure

- Every comparison is a table, with one row per case or option and one column per
  property that separates them.
- Every set of parallel statements is a labeled list, such as `Before` and `After`.
- Every relation between quantities is an equation, stated once, with the sentence
  around it kept minimal. It goes in a math block, or inline when it sits in a table
  cell.
- Every symbol of a block equation is defined in a `where:` list right under it, one
  bullet per symbol with its unit in brackets. `docs/explanations/thrust.md` shows the
  format.
- Every choice with consequences is a lead-in sentence ending in a colon, then one
  bullet per consequence or assumption, as in the end conditions of
  `docs/explanations/simulation_loop.md`. Older pages, such as
  `docs/explanations/mass_balance.md`, still write these as paragraphs.
- Prose is what remains: a lead-in, the reason under a table, a docstring paragraph.

## Sentences

- One sentence per line in issue and pull request bodies and in the published pages of
  `docs/`.
- One fact per sentence, or one cause joined to its consequence with "so" or "because".
- Clauses end in periods, where a semicolon or a joining colon would otherwise go.
- Short, plain sentences in English. The first one states the fact, once, with its
  number in place of a qualifier. Emphasis comes from order, with the important thing
  first.
- Guardrail: no rhetorical openers, "X, not Y" contrasts, heavy bolding or hedging.

## Words and numbers

- Standard propulsion terms: "biliquid", "characteristic length", "chamber filling
  time". An abbreviation is spelled out on first use.
- A word like "stiff", "diverges" or "unstable" comes with its number and mechanism, or
  is left out.
- Every number carries its case, its unit and what it is compared with.
- A grain geometry is named by its shape. BATES is computed in closed form and the
  others with the fast marching method, which is an implementation choice and no reason
  to call one "analytical".

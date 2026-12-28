# Writing

Issues, pull requests and docstrings are scannable. A reader gets the point from labels,
tables and equations before reading a sentence. The published pages in `docs/` read like
an engineering textbook: the argument builds in order and each sentence leads to the
next. Both share the structure, sentence and word rules below. In issues and pull
requests, `docs/ai/issues-and-pull-requests.md` comes first, and it prefers lists to
tables.

## Structure

- Every comparison of several cases or options is a table, with one row per case or
  option and one column per property that separates them.
- Every set of parallel statements is a list.
- Every relation between quantities is an equation, stated once. It goes in a math
  block, or inline when it sits in a table cell.
- Every symbol of a block equation is defined in a `where:` list right under it, one
  bullet per symbol with its unit in brackets. `docs/explanations/thrust.md` shows the
  format.
- Every choice with consequences is a lead-in sentence ending in a colon, then one
  bullet per consequence or assumption, as in the end conditions of
  `docs/explanations/simulation_loop.md`. Older pages, such as
  `docs/explanations/mass_balance.md`, still write these as paragraphs.
- In issues, pull requests and docstrings, prose is what remains: a lead-in, the reason
  under a table, a docstring paragraph.

## Textbook pages

- The page opens with the problem and why it matters, then says what it covers. A
  section opens by saying where it fits, as in "So far, the initial burning surface has
  been taken as known."
- The goal comes before the method: what is calculated and why, then how.
- A term is defined in plain words before it is used.
- Each step of an argument gets its own sentence, joined to the last by "because", "as a
  result" or "this is possible because". The reader should not have to unpack a cause
  and its effect from one dense sentence.
- Each section stays on the page's subject. Context the subject feeds into comes after
  it, as the coupling with the simulation follows the geometry in
  `docs/explanations/grain_regression.md`.
- `docs/explanations/grain_regression.md` and `docs/explanations/hybrid_regression.md`
  show the style. The other pages are still written in the scannable style.

## Sentences

- One sentence per line in issue and pull request bodies and in the published pages of
  `docs/`.
- In issues, pull requests and docstrings: one fact per sentence, or one cause joined to
  its consequence with "so" or "because". The first sentence states the fact, once, with
  its number in place of a qualifier.
- Clauses end in periods, where a semicolon or a joining colon would otherwise go.
- Plain English. Emphasis comes from order, with the important thing first.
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

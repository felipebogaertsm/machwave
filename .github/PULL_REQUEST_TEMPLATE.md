Closes #

- Before:
- After:
- New:

<!-- Each item gives the number that shows the difference. Drop "New" when nothing is
added. A reader who stops here knows what changes and by how much. A small change stops
here and fills in Verification. -->

<!--
Delete the sections below that do not apply. A bug, or a change to a physical model,
a solver, the simulation loop or the public API, keeps every one that applies.
-->

## Why

<!-- What is expected, with its source and its equation number or numerical property,
against the base branch and this branch. Under the table, one or two sentences with the
cause. The derivation stays in the issue. -->

| | Quantity |
| --- | --- |
| Expected (source, equation or property) | |
| Base branch | |
| This branch | |

## Approach

<!-- The options a reviewer would ask about, the chosen one marked, compared on what
separates them. Under the table, the reason in a line or two. -->

| Option | Property | Measured |
| --- | --- | --- |
| (chosen) | | |

## Results

<!-- The cases that show the problem, each with its parameters. The base branch column
gives the exact error or value. Under the table, why the change is expected. -->

| Case | Base branch | This branch | Difference |
| --- | --- | --- | --- |

## Performance

<!-- "Measured how" gives CPU or wall time and the number of runs. -->

| Case | Measured how | Base branch | This branch |
| --- | --- | --- | --- |

## Breaking changes

<!-- One row per thing that stops working for users. -->

| Before | After | What to do |
| --- | --- | --- |

## Verification

<!-- One row per new test. The first row is the evidence, the test that fails on the
base branch and passes on this one. A count of passing tests is not evidence. "Not run"
gives each `make` target that could not run and why. -->

| Test | Asserts | Base branch | This branch |
| --- | --- | --- | --- |

- Passed:
- Not run:

# Variant consistency · v0.2

Read the [proposal](proposal.md) and [scenarios](specs/variant-consistency/spec.md).
Complete groups in order and name each scenario in a pytest comment.

- [x] 1. Define the suite and result metadata, regenerate the JSON schema and test the opt-in.
- [x] 2. Implement the independent parts and focused tests.
  - [x] 2a. Validate complete groups across suite files before filtering.
  - [x] 2b. Compute pairwise verdict and value agreement, separating paraphrases and translations.
  - [x] 2c. Add explicit grouping of compatible approved benchmark pairs on export.
- [x] 3. Integrate the optional gate, private results, terminal, Markdown and JUnit. Test the CLI, offline replay, references and baseline compatibility.
- [x] 4. Ship a bilingual example, document the metrics and limits, and verify all local checks and distributions.

On 2026-12-28, `0.2.0.dev3` passed all 800 tests on Windows with Python
3.11.9, 3.12.16 and 3.13.14. Python 3.11 and 3.12 also passed the source
distribution tests against the installed wheel. One initial `--version` call
on the fresh 3.12 installation received an extra executable path as an argument.
Six subsequent checks passed in that installation, including the same command
and working directory. The cause was not reproduced.

Ruff, mypy, schema regeneration, strict OpenSpec validation and
`twine check --strict` passed. The bilingual example was checked against the
generated schema, the installed CLI and a scripted target. The shared SQL
reference test used a simulated read. No live tenant calls were made.

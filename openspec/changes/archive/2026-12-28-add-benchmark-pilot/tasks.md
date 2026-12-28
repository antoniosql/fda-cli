# Benchmark pilot measurement · v0.2

Read the proposal and scenarios before implementation. Name each test scenario
with `# R41 scenario:` and the matching title.

- [x] 1. Implement and test the independent components.
  - [x] 1a. Validate a paired plan, inputs, separate effort fields and group assignments.
  - [x] 1b. Record interactive phase timings in a reusable minutes file.
  - [x] 1c. Score suites against the independent control and aggregate quality and effort.
  - [x] 1d. Prepare a synthetic crossover exercise with fictional suites and independent material.
- [x] 2. Integrate both CLI commands and private input handling. Verify safe report output, real draft exports and the complete exercise.
- [x] 3. Document the procedure, denominators, limitations and synthetic results. Check development distributions, schemas and tests.

## Verification

On 2026-12-28, `0.2.0.dev8` passed 1,331 tests on Windows with Python
3.11.9, 3.12.16 and 3.13.14. The tests from the source distribution ran
against clean wheel installs on 3.11 and 3.12. Both produced byte-identical
JSON and Markdown reports to the local exercise. Schema regeneration, Ruff,
mypy, strict OpenSpec validation, `pip check` and `twine check --strict` passed.

The timer recorded all six activities with a pause in a scripted console
session. The exercise used two fictional reviewers with opposite assignments,
four business questions and six accepted cases per method. The control caught
the intentional transcription error. The manual suites had five correct checks
and the assisted suites had six. Both verified all four questions. The 30 and
18 active minutes were synthetic. The study with actual data owners remains
open under the original benchmark drafting change.

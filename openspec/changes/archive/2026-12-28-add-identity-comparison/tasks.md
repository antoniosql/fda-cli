# Identity comparison · v0.2

Read the [proposal](proposal.md) and [scenarios](specs/identity-comparison/spec.md).
Complete groups in order and name every scenario in a pytest comment.

- [x] 1. Define and test the independent boundaries.
  - [x] 1a. Validate the plan, selected questions, target and direct control offline.
  - [x] 1b. Resolve and isolate credentials, detect duplicate principals and guard renewal.
  - [x] 1c. Bind private run metadata and separate baseline selection, updates and comparisons.
  - [x] 1d. Analyse every attempt, compare profile pairs and render safe, replayable summaries.
- [x] 2. Integrate the commands, preflight, direct reads, runner, budgets and outputs. Exercise the complete lab flow with simulated services.
- [x] 3. Document the lab and limitations, package the plan and run local and installed checks.

On 2026-12-28, `0.2.0.dev4` passed all 938 tests on Windows with Python
3.11.9, 3.12.16 and 3.13.14. Python 3.11 and 3.12 ran the source distribution
tests against the installed wheel. One initial `--version` check on Python
3.11 received an extra executable path during parallel installation checks.
The same installation passed the rerun and five more console checks. The
cause remains undetermined. Ruff, mypy, schema regeneration, strict OpenSpec
validation and `twine check --strict` passed.

The local lab used two SQLite views over the fictional CSV, scripted
credentials and targets. Two source reads preceded all 14 questions. The
adverse test detected a restricted answer exposing the full France total.
A successful restricted read in a live Fabric tenant remains unverified.

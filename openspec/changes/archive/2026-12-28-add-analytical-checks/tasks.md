# Advanced analytical checks · v0.2

Read the [proposal](proposal.md) and [scenarios](specs/analytical-checks/spec.md).
Implement groups in order. Cover each named scenario in a pytest comment.

- [x] 1. Define the six strict suite models and shorthands. Test offline validation and update the generated suite schema.
- [x] 2. Implement deterministic checks and focused tests. The three parts below are independent.
  - [x] 2a. Parse Markdown tables and check a numeric cell by row and column.
  - [x] 2b. Compare exact ordered rankings and unordered sets from lists or a table column.
  - [x] 2c. Evaluate inclusive ranges, signed percentage changes and ISO date intervals.
- [x] 3. Verify runner integration, evaluator compatibility, private evidence, report privacy and offline replay with FakeTarget.
- [x] 4. Ship a fictional example, document supported formats and limitations, and run all local checks and strict OpenSpec validation.

On 2026-12-28, `0.2.0.dev1` passed all 511 tests on Windows with Python
3.11.9, 3.12.16 and 3.13.14. Python 3.11 and 3.12 ran the source distribution
tests against the installed wheel. Windows initially blocked the 3.11 console
launcher. After updating pip to 26.3.1 in the test environment and reinstalling
the wheel, both console tests passed. Ruff, mypy, schema regeneration, strict
OpenSpec validation and `twine check --strict` passed. The [example suite](../../../../examples/analytical/suite.yaml)
uses fictional data. Tests ran locally without Fabric or judge calls.

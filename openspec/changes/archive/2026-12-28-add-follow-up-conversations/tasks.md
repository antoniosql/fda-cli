# Follow-up questions · v0.2

Read the proposal and scenario files first. Add named scenario tests throughout.

- [x] 1. Implement and test the independent conversation components.
  - [x] 1a. Validate ordered nonblank questions, update the schema, offline warnings and variant handling.
  - [x] 1b. Implement client-managed exchanges in the targets, including retries, task recovery and concurrent isolation.
  - [x] 1c. Implement private records, aggregate counts and safe offline reports.
  - [x] 1d. Protect baseline and p95 comparisons when the conversation changes.
- [x] 2. Integrate the runner, whole-attempt budget, failure paths and final-only assertions. Verify through the CLI and real MCP SDK on loopback.
- [x] 3. Add a runnable example, update guides, package and verify the development build.

On 2026-12-28, `0.2.0.dev6` passed all 1,108 tests on Windows with Python
3.11.9, 3.12.16 and 3.13.14. Python 3.11 and 3.12 ran the source distribution
tests against clean installs of the wheel. Ruff, mypy, regenerated schemas,
strict OpenSpec validation and `twine check --strict` passed.

The Spanish example used scripted responses derived from the fictional CSV.
Two conversations and one direct question used seven questions in total.
Loopback tests with the real MCP client exercised concurrent histories, retries,
recovery and cancellation. The live Fabric quality check remains pending.

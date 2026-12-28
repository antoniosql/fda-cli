# Generated queries · v0.2

Read the proposal and scenario file before implementation. Cover each scenario
with a named test and use fictional data.

- [x] 1. Implement and test independent components.
  - [x] 1a. Validate query assertions, update schema, match fragments and explain offline compatibility.
  - [x] 1b. Accept trustworthy query evidence through the MCP adapter and protect answer boundaries.
  - [x] 1c. Record safe query coverage and expose it in terminal, Markdown and JUnit with offline replay.
  - [x] 1d. Add an optional coverage rule and isolate incompatible baseline pairs.
- [x] 2. Integrate the runner, commands and reports. Exercise the real MCP client, repeated and multi-turn cases, recovered tasks, legacy results and exit decisions.
- [x] 3. Ship a concrete example and documentation, regenerate schemas and verify the development distributions and local checks.

## Verification

On 2026-12-28, `0.2.0.dev7` passed 1,240 tests on Windows with Python
3.11.9, 3.12.16 and 3.13.14. Python 3.11 and 3.12 ran the source distribution
tests against clean installs of the wheel. The 3.12 launcher initially received
its own path as a command during the parallel checks. Repeating the version
check and running the suite in the same environment succeeded. Ruff, mypy,
schema regeneration, strict OpenSpec validation and `twine check --strict` passed.

The real MCP client exercised synthetic SQL, DAX and KQL responses on loopback.
The three example cases passed all six query checks. Changing the table to the
archive or withholding query evidence returned 1 under the example's strict gate.
The earlier Fabric lab sample did not contain a generated query. Confirmation
with a live agent that exposes queries remains open.

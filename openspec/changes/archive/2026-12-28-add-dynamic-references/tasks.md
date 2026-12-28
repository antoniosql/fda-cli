# Dynamic references · v0.2

Read the [proposal](proposal.md) and [scenarios](specs/dynamic-references/spec.md).
Complete the groups in order and name each scenario in a pytest comment.

- [x] 1. Define the suite opt-in, adapter contract and catalog shape. Regenerate the suite schema and test the opt-in.
- [x] 2. Implement the independent read paths and tests.
  - [x] 2a. Validate catalog permissions, destinations, statement subset and bindings offline.
  - [x] 2b. Read a SQL scalar via an optional ODBC adapter with Entra authentication.
  - [x] 2c. Read DAX and KQL scalars via the query APIs with independent token audiences.
- [x] 3. Integrate validation, run-start reads, budget, evidence, comparisons and failure handling. Test CLI runs, repetitions, reports and legacy suites.
- [x] 4. Document permissions, limitations and snapshots. Ship a fictional example, run all checks and verify the packages.

On 2026-12-28, `0.2.0.dev2` passed 685 tests on Windows with Python 3.11.9,
3.12.16 and 3.13.14. Python 3.11 and 3.12 ran the source distribution tests
against the installed wheel. Windows Application Control blocked two console
tests on a fresh Python 3.11 installation. The module entry point worked there
and all tests passed after upgrading the previous 3.11 development environment
from `dev1`. Ruff, mypy, schema regeneration, strict OpenSpec validation,
`twine check --strict` and the optional SQL extra installation passed.

Tests used fake targets, local HTTP fixtures and a simulated ODBC driver with
an in-memory SQL example. No live tenant calls were made. Microsoft ODBC
Driver 18 was absent. Live SQL, DAX and KQL access still needs verification
against a controlled dataset with read permissions.

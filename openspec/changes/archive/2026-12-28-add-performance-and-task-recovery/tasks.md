# Performance and recovery · v0.2

Read [the proposal](proposal.md) and both scenario files before implementation.
Work in order and label scenario tests with their requirement number.

- [x] 1. Implement and test the independent components.
  - [x] 1a. R46 distributions, ranking and compatible optional latency gates.
  - [x] 1b. R46 terminal, Markdown and JUnit presentation and offline compatibility.
  - [x] 1c. R47 task negotiation, polling, result retrieval and recovery lifecycle.
  - [x] 1d. R47 exercise the real SDK over a loopback server and count calls.
- [x] 2. Integrate both features with CLI runs, metrics, identity isolation, budgets and private offline results. Test the end-to-end decisions.
- [x] 3. Document behaviour and limits, build and verify distributions and local checks.

On 2026-12-28, `0.2.0.dev5` passed all 1,037 tests on Windows with Python
3.11.9, 3.12.16 and 3.13.14. Python 3.11 and 3.12 ran the source distribution
tests against clean installs of the wheel. Ruff, mypy, schema regeneration,
strict OpenSpec validation and `twine check --strict` passed.

At a configured limit of 20%, a 20% p95 increase passed and a 20.01%
increase returned exit 1. The loopback server and real MCP SDK exercised
concurrent tasks, rejected and ambiguous submissions, expired sessions,
interrupted polls and result downloads. A recovered answer used one
question and one measurement. No live Fabric task capability was assumed.

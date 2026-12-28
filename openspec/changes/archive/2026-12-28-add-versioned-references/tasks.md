# Versioned references · v0.2

Use the [worked example](design.md) and add a
pytest case for every [scenario](specs/versioned-references/spec.md), named in
a comment such as `# R40 scenario: Correct answer after a restatement`.

- [x] 1. Add fictional approved revisions and frozen snapshots. Test the original, latest and inclusive historical cutoffs, missing history, conflicting approvals and visibility.
- [x] 2. Add the opt-in numeric reference and offline validation. Regenerate the suite schema. Verify legacy suites and keep `reference_query` inert.
- [x] 3. Resolve approved evidence once per run from a local source. Test repetitions across a revision boundary and stale expectations with both correct and stale answers.
- [x] 4. Implement comparison eligibility and diagnostics. Test frozen regressions, mixed and empty comparison sets, absolute thresholds and evaluator changes.
- [x] 5. Persist private evidence and verify offline report reproduction, privacy and unchanged baselines with `FakeTarget`. Document the workflow and run the complete local checks.

On 2026-12-28, `0.2.0.dev0` passed all 379 tests on Windows with Python
3.11.9, 3.12.16 and 3.13.14. The tests from the source distribution passed
against the installed wheel on Python 3.11 and 3.12. Ruff, mypy, schema
regeneration, strict OpenSpec validation and `twine check --strict` passed.
The [walkthrough](../../../../docs/versioned-references.md) uses fictional data.
All tests used local fixtures or mock services.

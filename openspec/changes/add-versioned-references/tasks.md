# Versioned references · v0.2

Implementation remains pending. Use the [worked example](design.md) and add a
pytest case for every [scenario](specs/versioned-references/spec.md), named in
a comment such as `# R40 scenario: Correct answer after a restatement`.

- [ ] 1. Add fictional approved revisions and frozen snapshots. Test the original, latest and inclusive historical cutoffs, missing history, conflicting approvals and visibility.
- [ ] 2. Add the opt-in numeric reference and offline validation. Regenerate the suite schema. Verify legacy suites and keep `reference_query` inert.
- [ ] 3. Resolve approved evidence once per run from a local source. Test repetitions across a revision boundary and stale expectations with both correct and stale answers.
- [ ] 4. Implement comparison eligibility and diagnostics. Test frozen regressions, mixed and empty comparison sets, absolute thresholds and evaluator changes.
- [ ] 5. Persist private evidence and verify offline report reproduction, privacy and unchanged baselines with `FakeTarget`. Document the workflow and run the complete local checks.

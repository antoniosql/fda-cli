# Assisted benchmark drafting · v0.2

Implementation remains pending. Cover each [scenario](specs/benchmark-drafting/spec.md)
with a named pytest comment such as `# R41 scenario: Recheck edited cases`.

- [ ] 1. Define local inputs and a private draft format with evidence, scope, stable IDs and review state. Add fictional fixtures.
- [ ] 2. Generate candidate questions and checks. Test model opt-in, missing evidence and isolation from the agent under test.
- [ ] 3. Support owner review, rejection, deferral and reapproval after edits. Verify that only supported cases can be approved.
- [ ] 4. Export approved cases to a new suite. Validate offline and test duplicate IDs, existing files and compatibility with CSV import.
- [ ] 5. Run the [timed pilot](design.md#measure-the-owners-time), compare coverage and accuracy, and document observed effort and limitations.

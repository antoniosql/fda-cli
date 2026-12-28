# Assisted benchmark drafting · v0.2

Cover each [scenario](specs/benchmark-drafting/spec.md)
with a named pytest comment such as `# R41 scenario: Recheck edited cases`.

- [x] 1. Define local inputs and a private draft format with evidence, scope, stable IDs and review state. Add fictional fixtures.
- [x] 2. Generate candidate questions and checks. Test model opt-in, missing evidence and isolation from the agent under test.
- [x] 3. Support owner review, rejection, deferral and reapproval after edits. Verify that only supported cases can be approved.
- [x] 4. Export approved cases to a new suite. Validate offline and test duplicate IDs, existing files and compatibility with CSV import.
- [ ] 5. Run the [timed pilot](design.md#measure-the-owners-time), compare coverage and accuracy, and document observed effort and limitations.

The [walkthrough](../../../docs/benchmark-drafting.md) uses fictional data. Offline
tests cover the four scenarios, including optional model calls with a mock transport.
The [measurement procedure](../../../docs/benchmark-pilot.md) has been exercised
with fictional times, two reviewers and an intentional check error. Task 5
remains open for observed owner time and accuracy with real reviewers.

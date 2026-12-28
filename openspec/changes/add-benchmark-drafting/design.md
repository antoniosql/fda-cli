# Assisted benchmark preparation

**v0.2 · R41.** A data owner chooses the business questions that
matter and verifies the answers. The CLI drafts question variants and checks,
then converts approved cases to suite YAML.

## From a report to a test

Assume the owner provides a definition of net revenue, two frequently asked
questions and an approved Q2 2025 report export. Row 7 gives EUR 10,000,000
as originally reported for all markets. The export has no country breakdown.
The following examples use fictional data.

| Draft question | Proposed check and evidence | Owner decision |
| --- | --- | --- |
| What was our originally reported net revenue for Q2 2025 in EUR? | Scoped numeric check using row 7, all markets | Verify the figure, period and currency, then approve |
| What were our Q2 sales? | The quarter lacks a year and sales may mean gross sales | Edit to clarify year, metric and original reporting basis, then verify and approve as a paraphrase |
| What was Spain's net revenue for Q2 2025? | Missing country breakdown | Leave pending until an independent source supplies the figure |

Export the first two as distinct cases with stable IDs. The third stays outside
the suite. If Finance later revises Q2, keep the original and latest questions
distinct as described in [R40](../../../docs/versioned-references.md).

## Draft, review and export

1. **Select input.** Start with local KPI descriptions, report extracts or existing
   business questions. Show what will be used. Sending content to a configured
   model requires explicit opt-in. Keep Fabric credentials out of model requests.
2. **Draft candidates.** Propose questions, paraphrases and checks. Prefer
   deterministic assertions. Carry the source reference and any relevant period,
   unit, filters and revision into review. A generated answer or a reply from
   the agent under test cannot establish the expected result.
3. **Review locally.** Show each question, proposed check, expected answer and
   supporting evidence together. The owner can edit, approve, reject or defer.
   Missing or conflicting evidence blocks approval until resolved. Changing a
   question, check or its evidence invalidates that case's approval.
4. **Export explicitly.** Only approved cases enter a new suite. Validate it
   offline and flag duplicate IDs. Preserve the private review record separately
   from the suite. Never overwrite an existing suite or run tests during export.

## Measure the owner's time

Pilot with two comparable groups of questions covering the same mix of metrics,
filters and historical periods. Prepare one manually and the other with drafting
assistance. Alternate which group gets assistance across reviewers.

Record the owner's active minutes for source preparation, drafting, verification
and corrections, including rejected drafts. Track model wait time and engineering
work separately. Report total owner time, accepted cases, minutes per accepted
case and business questions covered. Count paraphrases separately from distinct
questions. Check both suites against the same independent evidence before comparing
time. Report the sample size and unresolved cases alongside any estimate.

See the [pilot guide](../../../docs/benchmark-pilot.md) for timer commands,
assignment checks, a fictional exercise and the comparison rules.

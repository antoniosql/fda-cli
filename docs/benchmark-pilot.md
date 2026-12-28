# Measure benchmark preparation

Compare manual work with [assisted drafting](benchmark-drafting.md). The pilot
records the data owner's active minutes and checks the submitted suites against
a separate numeric control. Both commands run offline. They leave the agent,
judge, review records and baselines alone.

## Reproduce the synthetic exercise

From the repository root or extracted source distribution, run the following
command with a new output directory.

```sh
fda-cli benchmark pilot examples/benchmark/pilot/pilot.yaml --out out/pilot
```

Open `out/pilot/pilot.md` for the comparison or `out/pilot/pilot.json` for
machine-readable aggregates. The [plan](../examples/benchmark/pilot/pilot.yaml)
uses two fictional reviewers and four sessions. Each reviewer prepares one
quarter manually and the other with assistance. The second reviewer swaps
quarters. Both methods cover revenue and order count.

| Synthetic result | Manual | Assisted |
| --- | ---: | ---: |
| Active owner minutes | 30 | 18 |
| Accepted cases | 6 | 6 |
| Correct checks | 5 | 6 |
| Accuracy among resolved checks | 83.3% | 100% |
| Questions with a correct check | 4 of 4 | 4 of 4 |
| Extra phrasings | 2 | 2 |
| Minutes per accepted case | 5 | 3 |
| Minutes per correct case | 6 | 3 |

One [manual paraphrase](../examples/benchmark/pilot/manual-b.yaml) deliberately
drops a zero. The primary check still has the right amount, so the error reduces
accuracy while leaving verified coverage intact. Both assisted suites came
from the regular draft, review and export commands using [fictional drafting
material](../examples/benchmark/pilot/draft-material.yaml). The comparison
uses [separate control rows](../examples/benchmark/pilot/control.yaml).
The times are invented to test the arithmetic. Actual owner effort remains
unmeasured.

## Prepare a study

1. Select the business questions and an independent reviewer-approved report.
   Create a control file using the [material format](benchmark-drafting.md#prepare-your-own-material).
   Give each distinct scope and revision its own request ID. Keep the control
   separate from material used for drafting. No agent response establishes a target.
2. Pair comparable requests in groups `a` and `b`. Each pair needs the same
   metric, unit, period granularity, filter count and revision label. Check
   difficulty and filter meaning yourself. Assign every request once.
3. Give each reviewer a private ID. Assign one group to each method per
   reviewer. Reverse the groups for the next reviewer. Balance assignments
   and alternate which method goes first to reduce practice effects.
4. Time the entire preparation and review of each session, including rejected
   proposals. Keep only accepted cases in the manual suite. For assisted
   sessions, use a fresh draft and explicitly approve and export verified cases.
   Keep both methods' inputs, suites and timing files private.

### Time a session

Run the timer in a separate terminal. Use a fresh file for each session.

```sh
fda-cli benchmark time --out study/manual-a-minutes.yaml
```

It starts paused. Type an activity and press Enter to start or switch. Each
switch closes the previous interval. Returning to an activity adds time.

| Input | Activity |
| --- | --- |
| `preparation` | Select sources and prepare the materials |
| `drafting` | Write cases or prepare draft requests |
| `verification` | Check wording, figures and evidence, including rejected work |
| `corrections` | Edit proposals and review corrections |
| `model_wait` | Wait for the model without doing other work |
| `engineering` | Work on setup or integration |
| `pause` | Stop counting until the next activity |
| `finish` | Save all six durations in minutes |
| `cancel` | End without saving |

Owner time sums the first four activities. Model wait and engineering are
reported separately. There must be some active owner time. If you already have
timings, use an inline `minutes` mapping as in the example. Enter the four owner
fields as finite, nonnegative numbers. The other two default to zero.

### Connect the files

Save a plan such as the following in `study/pilot.yaml`. Use `observed` only
for real sessions. The CLI relies on this declaration. Relative paths start
at the plan's directory.

```yaml
version: 1
sample: observed
material: control.yaml
pairs:
  - {a: q1-revenue, b: q2-revenue}
  - {a: q1-orders, b: q2-orders}
reviewers:
  - id: reviewer-1
    manual: {group: a, suite: manual-a.yaml, minutes: manual-a-minutes.yaml}
    assisted: {group: b, suite: assisted-b.yaml, minutes: assisted-b-minutes.yaml}
  - id: reviewer-2
    manual: {group: b, suite: manual-b.yaml, minutes: manual-b-minutes.yaml}
    assisted: {group: a, suite: assisted-a.yaml, minutes: assisted-a-minutes.yaml}
```

Each suite must pass offline validation, use the control's agent and contain
only assigned IDs. Pilot validation requires finite YAML numbers for amounts
and tolerances. Use the request ID for the primary wording and append
`-alt` for a distinct paraphrase. Omit `suite` when the reviewer accepted
no cases. Their time still counts. Never reuse another session's file.

```sh
fda-cli benchmark pilot study/pilot.yaml --out out/study-01
```

Exit 0 means the comparison completed, even when it found incorrect checks.
Invalid inputs or an occupied destination return 2. Reports exclude questions,
figures, source references, paths and individual identifiers.

## Read the comparison

- **Accepted cases** count submitted cases. Each requires one fixed scoped
  numeric check. The request ID establishes the intended revision. The audit
  compares the metric, period, unit, filter set and exact amount. Tolerances
  do not excuse transcription errors. Locale controls parsing only.
- **Accuracy** divides correct checks by correct plus incorrect checks.
  Missing or conflicting control values count as unresolved. A human must
  still verify wording, tolerances, approval history and report provenance.
- **Coverage** divides covered questions by assigned questions, counting each
  request once per reviewer. Verified coverage requires at least one correct
  check for the question. The report also counts distinct requests across
  reviewers and extra phrasings separately. A lone alternate covers one question.
- **Effort** divides total active owner minutes by the corresponding total of
  accepted cases, correct cases or verified questions. Use the last metric
  when the methods produce different numbers of paraphrases. Undefined ratios
  appear as `n/a` in Markdown and `null` in JSON.
- **Time difference** uses manual minutes per correct case as the reference.
  A negative `saving_pct` means assistance took longer. The estimate is withheld
  when assignments are unbalanced, the verified request IDs or frequencies
  differ, control evidence is unresolved or either method has no correct cases.
  Report the sample size and limitations with any result.

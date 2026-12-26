# Change: More reliable evaluation of analytical answers

## Why

An agent can quote the right amount for the wrong year, omit the reason for a change or
give two different answers that both pass. A single case verdict hides these distinctions.
We also need to know how often an automated judge accepts an answer a reviewer would reject.

## What Changes

Extend [core evaluation](../add-core-evaluation/proposal.md) with five capabilities
for v0.1. Local tests use simulated model responses. The [live validation guide](../../../docs/live-validation.md#human-reviewed-calibration-v1)
records the checks with a configured model and the human-reviewed comparison.

| ID | User question | Behaviour |
| --- | --- | --- |
| [R24](specs/evaluation/spec.md#requirement-scoped-numeric-assertions-r24) | Is this the requested figure? | Bind a number to a metric, period, unit and filters in the answer. |
| [R25](specs/evaluation/spec.md#requirement-semantic-evaluation-with-g-eval-r25) | Is the explanation correct and complete? | Score each requested rubric separately with the built-in `geval` check. |
| [R26](specs/evaluation/spec.md#requirement-factual-correctness-r26) | Which facts are supported or missing? | Compute precision, recall or F1 from claims checked against a curated reference. |
| [R27](specs/reporting/spec.md) | How often is the agent right and how stable are its answers? | Show attempt pass rates, agreement between verdicts and variation in comparable figures. |
| [R28](specs/calibration/spec.md) | Can I trust the judge? | Replay reviewed answers, quantify mistakes and compare evaluators on the same labels. |

## Impact

- Extend version 1 suites additively. Keep existing `numeric`, `llm_judge`, repetition policies,
  case pass rates and absolute threshold rules. Require explicit opt-in for each scored check.
- Include the scored checks in the standard installation (R30). Reuse the configured
  judge and share factual evidence within one answer. No SQL execution, query traces
  or second Fabric call are required.
- Preserve suite syntax and thresholds. The built-in evaluators have their own prompts
  and scoring rules. Recalibrate on reviewed answers and save a new reviewed baseline
  before applying relative thresholds to runs that use these checks.
- Extend private results, offline reporting and baseline compatibility checks. Keep
  the five metrics independent of any deployment, scheduling or workflow service.
- Share the calibration set with [core task 3.6](../add-core-evaluation/tasks.md).
  This change owns its format, evaluation and acceptance tests. The core checklist tracks
  the same deliverable.

The [design](design.md) defines the interfaces. The [tasks](tasks.md) track
implementation and verification. All deltas are additions to the existing contracts.
Archive the core change first so that R1–R15 retain their original definitions.

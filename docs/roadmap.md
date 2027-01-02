# Roadmap

The first milestone is a reliable evaluation from a terminal. Each later milestone extends
what a team can learn about its agent. The [specification](specification.md) defines the
current targets. The [active checklist](../openspec/changes/add-core-evaluation/tasks.md)
tracks implementation and verification.

## v0.1 · Core evaluation

**Can I tell whether my published agent answers correctly and consistently?**

- Validate YAML locally and import Microsoft's ground-truth CSV (R1–R3).
- Verify MCP connectivity, authentication and response shape with a real agent. Bound
  concurrency, retries and question cost. Repeat cases and report instability (R4–R6).
- Check numbers, text, patterns, refusals and latency. Use an optional judge for
  semantic equivalence (R9, R10).
- Compare runs using a local baseline chosen by the user. Apply configurable thresholds
  and provide clear exit codes, JSON, JSONL, Markdown and JUnit (R12–R15).

**Release demonstration.** Run at least 30 test cases against a controlled dataset,
save a reviewed result, detect a known regression and verify the fix. Reproduce the report
offline. Confirm the first evaluation is achievable in 30 minutes with an existing agent.

### v0.1 evaluation extensions

The [metrics change](../openspec/changes/add-evaluation-metrics/proposal.md) and
[checklist](../openspec/changes/add-evaluation-metrics/tasks.md) cover five additions.

- Bind figures to explicit metrics, periods, units and filter labels (R24).
- Score explanation correctness and completeness with built-in rubrics (R25).
- Measure factual precision, recall and F1 against a curated reference (R26).
- Report pass rate per attempt and consistency of verdicts and scoped figures (R27).
- Compare these evaluators with the binary judge on at least 20 human-labelled answers
  and document the mistakes and cost of each (R28, core task 3.6).

## v0.2 · Advanced evaluation

**Can I trust the answer when the data, wording or identity changes?**

**Available in the development build**

- Ask [follow-up questions](conversations.md) with client-managed context.
  Compare the final response with a direct question and repeat each conversation
  independently (R7). Live quality verification remains open.
- Check [generated SQL, DAX and KQL](generated-queries.md) supplied by MCP
  and optionally require evidence for every check (R11). The earlier lab
  sample contained no query. Live verification with query attachments remains open.
- [Draft benchmark cases](benchmark-drafting.md)
  from KPI definitions, report exports or frequently asked questions supplied by
  the team. Let the data owner edit, approve or reject each question and check.
  Export only approved cases with independently verified answers (R41).
  [Measure preparation time, accuracy and coverage](benchmark-pilot.md) using
  a separate control. The synthetic exercise is complete. The [timed owner
  pilot](../openspec/changes/add-benchmark-drafting/tasks.md) is pending.
- Test [restated quarters](versioned-references.md)
  against the original figure, the latest approved revision or the figure known at a
  specified time. Flag stale expectations separately from agent regressions (R40).
- Check [rankings, sets and table cells](analytical-evaluation.md#check-rankings-and-table-cells),
  numeric ranges, signed percentage changes and date intervals without a judge (R42).
- Run [reviewed SQL, DAX and KQL queries](dynamic-references.md) independently of
  the agent before asking it a question. Check each attempt against the same
  numeric result without a judge and compare only compatible snapshots (R43).
- Compare [paraphrases and translations](variant-consistency.md) by verdict and
  observed value. Identify conflicting cases and optionally fail the run (R44).
- Compare [identities and row-level visibility](identity-comparison.md) on the
  same questions. Check source counts before opening separate sessions and
  keep baselines isolated (R45). A successful live restricted read is still pending.
- Measure [response times](performance-and-recovery.md), highlight slow cases and
  optionally enforce absolute and relative p95 limits (R46).
- [Resume accepted MCP tasks](performance-and-recovery.md#recover-an-interrupted-task)
  after a dropped connection (R47). Local tests verify a single submission.
  Check task support on a published Fabric endpoint when available.

**Planned for v0.2**

- Add a `clarification` assertion for deliberately ambiguous questions (R48).
  Let the case author choose whether the agent must ask for clarification
  before giving a figure or may proceed with an explicit assumption. Cover
  fiscal versus calendar periods and competing definitions of a metric.
  Fail answers that silently choose an interpretation.

**Clarification example.** For “What was revenue last quarter?”, pass “Do you mean
the fiscal or calendar quarter?” Accept “Assuming you mean the calendar quarter,
revenue was €2M” only when the case allows it. Fail “Revenue was €2M. Would you
like a breakdown?” because the follow-up leaves the period unresolved.

**Benchmark preparation.** Start with a revenue KPI and a report export. Review
two proposed phrasings and a question missing an approved figure. Export the
verified cases, validate the suite offline and measure the data owner's review time.

**Evaluation.** After Finance restates Q2, accept the revised total for a current
question and the original total for a historical question. Reject a stale current answer.
Repeat the test on a frozen snapshot to isolate an agent regression. Also show an
incorrect ranking, a figure under the wrong table header and inconsistent answers to
two phrasings of the same question.

## v0.3 · Diagnostics and recommendations

**What should I investigate after a failure?**

- Inspect generated queries where available. Group repeated failures and distinguish
  changes in query behaviour from differences in wording.
- Suggest reviewable example queries for SQL or KQL (R18) and verified-answer candidates
  for semantic models (R19). Leave changes to the agent and data model to the user.
- Explain case-level differences between saved runs, including instability and latency.

**Demonstration.** Trace a failing question to supporting evidence, propose a correction
for the relevant data source and evaluate the published correction.

## v1.0 · Stable CLI

Stabilise suite and result schemas, configuration, commands, exit codes and extension
points. Publish migration guidance, compatibility tests and examples for interactive and
unattended use. A user should be able to upgrade and compare supported historical results.

## Optional integrations

Existing workflows can invoke the CLI and consume its files and exit codes. The caller
manages publishing, workspaces, artifact storage, scheduling and merge policies.

Native SDK evaluation (R8), OneLake persistence (R17), Foundry export (R21), ASSERT (R22)
and OpenTelemetry (R23) are candidates for separate adapters if users need them. Each needs
a scoped proposal and an independently testable contract before implementation.

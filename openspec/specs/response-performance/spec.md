# Response time distributions and regressions

## Purpose

Measure response times and variation across attempts, identify slow cases
and apply optional p95 limits to the current run and comparable baseline
measurements. See the [usage guide](../../../docs/performance-and-recovery.md).

## Requirements

### Requirement: Response time distributions and regressions (R46)

The CLI SHALL measure target response times in seconds independently of answer
correctness and judge latency. Preserve the existing per-attempt `max_latency_s`.

#### Scenario: Distribution and coverage

- **WHEN** a case or run contains recorded latencies
- **THEN** pool all finite nonnegative target timings across actual attempts, including failed assertions. Exclude target errors, absent, boolean and invalid readings. Report measured and missing counts separately from unstarted attempts.
- **AND** compute arithmetic mean, median, nearest-rank p90, p95 and p99, population standard deviation and coefficient of variation as a ratio. Empty statistics and a zero-mean coefficient are null. A single observation has zero spread.

#### Scenario: Slowest questions

- **WHEN** comparing the response times of cases
- **THEN** rank up to five measured cases by decreasing mean with case ID as the tie-breaker. Give counts, means and p95. Never expose answer or question content.

#### Scenario: Optional p95 limits

- **WHEN** `gate.max_p95_latency_s` or `gate.max_latency_regression_pct` is configured
- **THEN** accept finite nonnegative numbers only. Fail with exit 1 above a configured limit, never at equality. Compare the absolute threshold with the measured run p95. The relative threshold uses percentage change of pooled p95 over compatible pairs. Keep existing absolute, critical, consistency and budget rules. Both limits are disabled by default.
- **AND** warn on missing evidence or a zero reference p95 instead of inventing a change. Save the original decision, eligible case count, both comparable p95s and percentage change.

#### Scenario: Comparable performance

- **WHEN** a baseline exists
- **THEN** compare only matching agent, environment, mode, target, concurrency, identity context, judge settings, case ID, question, evaluator hash and repetition count. Require complete timings on both sides and respect reference snapshot and visibility exclusions. Exclude new or removed cases. Preserve per-case p95 changes separately from percentage point deltas.
- **AND** do not use missing legacy context to enforce relative latency limits. Continue applying absolute limits to the current run.

#### Scenario: Performance reports and replay

- **WHEN** running or rendering private results
- **THEN** write case statistics to JSON and JSONL, run metrics and comparisons to JSON. Show distribution, coverage, slowest IDs and baseline comparison in terminal and default Markdown. Include safe JUnit latency properties while preserving case verdicts. Old files remain readable. Recompute missing metrics from attempts and reproduce saved decisions offline.

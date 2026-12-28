# Specs

Implemented capabilities with archived changes.

- [Conversations and follow-ups (R7)](conversations/spec.md) covers isolated
  exchanges, complete repetitions, private evidence and final-answer evaluation.
- [Generated query checks (R11)](generated-queries/spec.md) covers SQL, DAX
  and KQL evidence, fragment matching, coverage and comparable baselines.
- [Judge connection (R29, R32)](judge-transport/spec.md) covers the independent model
  connection and protocol selection shared by evaluation and calibration.
- [Built-in scoring (R30)](built-in-scoring/spec.md) defines rubric scoring, factual
  evidence sharing and comparison safeguards.
- [Installed CLI (R31)](installed-cli/spec.md) covers the console command and explicit
  environment files.
- [Fabric answer handling (R33)](fabric-answers/spec.md) separates verified export
  notices from the answer and preserves private evidence.
- [Evaluation run reliability (R34–R37)](run-reliability/spec.md) covers attempt
  budgets, MCP session recovery, diagnostics and local refusal checks.
- [Application identity (R38)](application-identity/spec.md) defines explicit
  application authentication and missing credential handling.
- [Local project setup (R39)](local-project/spec.md) covers the offline starter
  project and conflict handling.
- [Versioned numeric references (R40)](versioned-references/spec.md) selects
  approved figures and identifies comparisons affected by revised data.
- [Benchmark preparation pilot (R41)](benchmark-pilot/spec.md) covers activity
  timing, paired assignments and independent checks of both methods.
- [Analytical checks (R42)](analytical-checks/spec.md) covers rankings, sets,
  table cells, numeric ranges, percentage changes and calendar intervals.
- [Dynamic numeric references (R43)](dynamic-references/spec.md) covers reviewed
  SQL, DAX and KQL reads, private observations and comparable snapshots.
- [Consistency across paraphrases and languages (R44)](variant-consistency/spec.md)
  covers grouped questions, verdict and value comparisons and the optional failure rule.
- [Identity and RLS comparisons (R45)](identity-comparison/spec.md) covers
  independent credentials, source controls, profile comparisons and separate baselines.
- [Response time distributions (R46)](response-performance/spec.md) defines
  timing coverage, slow cases, comparable p95 changes and optional limits.
- [Recover accepted MCP tasks (R47)](task-recovery/spec.md) covers negotiation,
  polling and recovery without resubmitting accepted work.

The [core evaluation](../changes/add-core-evaluation/proposal.md),
[metrics](../changes/add-evaluation-metrics/proposal.md) and
[benchmark drafting](../changes/add-benchmark-drafting/proposal.md) changes are still active.

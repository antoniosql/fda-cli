# Specs

Implemented capabilities with archived changes.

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

The [core evaluation](../changes/add-core-evaluation/proposal.md) and
[metrics](../changes/add-evaluation-metrics/proposal.md) changes are still active.

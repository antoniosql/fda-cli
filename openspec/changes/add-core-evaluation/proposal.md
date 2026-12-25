# Change: Core evaluation for Microsoft Fabric Data Agents (v0.1)

## Why

A developer needs to know which answers are correct, which vary across attempts and which
changed after editing an agent or its data model. They should be able to answer those
questions from a terminal with a published agent and a representative identity.

## What Changes

- ADDED `suites` (R1–R3). Validate YAML offline, filter cases and import Microsoft's ground-truth CSV.
- ADDED `execution` (R4–R6). Ask the published agent over MCP with bounded concurrency,
  repetitions, aggregation policies, retries and a question budget.
- ADDED `evaluation` (R9, R10). Use deterministic checks first and an optional LLM judge
  compatible with Microsoft's `critic_prompt`.
- ADDED `gate` (R12–R14). Compare against an optional, user-selected results file. Apply
  configurable thresholds and save a reviewed run as a local baseline on explicit request.
- ADDED `reporting` (R15). Summarise case outcomes in the terminal, write JSON, JSONL,
  Markdown and JUnit, and render saved results offline with the original threshold decision.

The caller handles publishing, scheduling, artifact storage and any decisions about a merge.
See the [roadmap](../../../docs/roadmap.md) for later evaluation and diagnostic work.

## Impact

- The CLI and quickstart support local evaluation of any published Fabric Data Agent.
- The five new specifications cover the CLI contract, including files and exit codes.
- The MCP adapter requires verification against a published agent in task group 0.
- Saved results remain readable, including those without a threshold decision. Migrate
  early judge configurations to the [independent connection](../../../docs/local-evaluation.md#use-a-judge).

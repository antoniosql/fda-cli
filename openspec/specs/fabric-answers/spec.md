# Fabric answer handling

## Purpose

Evaluate the agent's answer separately from verified export notices. Preserve the
original text for private review and keep attachment data out of reports and judge requests.

## Requirements

### Requirement: Separate verified Fabric CSV export notices (R33)

The Fabric MCP adapter SHALL separate the terminal file-generation notice from the
answer only when supported by matching embedded CSV evidence.

#### Scenario: Matching CSV attachment

- **WHEN** a successful text answer ends with Fabric's separate generated-files paragraph naming an attached CSV
- **THEN** evaluate only the preceding answer, including for judges, without inspecting the CSV rows
- **AND** preserve the original text in private JSON and JSONL when it differs, excluding resource contents, links and metadata

#### Scenario: Unverified or ambiguous notice

- **WHEN** evidence is absent or mismatched, the notice is part of substantive text, or no answer precedes it
- **THEN** keep the original answer unchanged and preserve normal error handling

#### Scenario: Private evidence round trip

- **WHEN** saving and reloading results with or without the additional evidence
- **THEN** older results remain readable and the extra original text is never included in Markdown, terminal output or JUnit

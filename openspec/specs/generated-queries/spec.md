# Generated query checks

## Purpose

Check the SQL, DAX or KQL supplied with a final answer. Make unavailable evidence
visible and keep query text out of reports and judge prompts. See the
[usage guide](../../../docs/generated-queries.md).

## Requirements

### Requirement: Check the generated query when supplied by the target (R11)

The CLI SHALL check generated SQL, DAX and KQL independently of the final
answer and author-supplied references. A check SHALL require usable evidence.

#### Scenario: Query assertion authoring

- **WHEN** a suite uses `query_contains` or `query_not_contains`
- **THEN** accept a nonblank string, nonempty string list or an object with `values`, optional `mode` (`all` or `any`), strict `case_sensitive` and optional `language` (`sql`, `dax` or `kql`). Reject blank or normalised-empty fragments, invalid fields and invalid types offline with file, field and line.
- **AND** keep prior syntax. The positive default is `all` and the negative default is `any`. Validate compatible languages in R44, preserve the R45 exclusion and warn offline that these checks require generated queries without displaying fragments.

#### Scenario: Independent fragment checks

- **WHEN** the final response contains one or more eligible query steps
- **THEN** match literal substrings with accent normalisation, optional case sensitivity and collapsed whitespace. Evaluate the selected mode inside each query independently. A positive check needs a matching query. A negative check fails if any query matches. Never join separate statements from different steps.
- **AND** optionally restrict checks to the declared language, never guessing a language from text. Keep query text and expected fragments out of reasons and details.

#### Scenario: Missing or incomplete evidence

- **WHEN** steps are absent, empty, blank, unrelated, malformed, conflicting or unavailable in the requested language
- **THEN** both query kinds are `skipped` with a safe reason. Never pass a negative check on missing evidence or a partial set of unusable query records. A check scoped to a language cannot use an unlabelled query. Query-only attempts are skipped in the absence of other verdicts. Other assertions retain their existing decisions.

#### Scenario: Embedded and structured queries

- **WHEN** the MCP tool supplies generated queries
- **THEN** recognise embedded textual `file:///query-N` resources with matching SQL, DAX or KQL suffix and MIME type. Also support explicitly tagged query records in `structuredContent.steps` as a compatibility format. Distinguish languages, preserve step boundaries and discard unusable traces safely.
- **AND** never follow links, run code or infer queries from answer text, CSV, attachment titles, arbitrary metadata, reference definitions or tool inputs. Exclude mirrored structured query payloads from answers, raw exports, prior turns and judge requests. Preserve R33 cleanup.

#### Scenario: Turn and task isolation

- **WHEN** a case repeats, overlaps other cases, asks follow-ups or retrieves an accepted task
- **THEN** check only the current attempt's final response, including the final result after recovery. Keep earlier queries out of follow-up context. Make no additional requests or budget charges for query checks.

#### Scenario: Private coverage and replay

- **WHEN** saving results or rendering reports
- **THEN** report evaluated, passed, failed and skipped query assertion counts per case and run. Make skipped coverage visible even when answer checks pass. Preserve the original gate on replay and read earlier results. Keep generated queries, expected fragments, trace metadata and attachments out of terminal, Markdown, JUnit, JSON and JSONL. Never expose legacy raw query reasons in reports, including detailed Markdown.

#### Scenario: Optional coverage rule

- **WHEN** `gate.fail_on_missing_query` is explicitly true and at least one query check was skipped
- **THEN** fail the gate with exit 1 and safe case IDs. Default to false. Preserve critical, budget, identity and infrastructure decisions. Never turn a skipped check into a successful check.

#### Scenario: Comparable query evidence

- **WHEN** comparing cases with query checks
- **THEN** require compatible questions, a matching versioned evaluator fingerprint and complete query verdicts for every repetition on both sides. Exclude incompatible or missing evidence from regressions, rate deltas and p95 comparisons without removing compatible peers. Allow changed generated queries to produce a regression. Continue applying absolute rules.

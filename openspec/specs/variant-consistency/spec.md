# Consistency across paraphrases and languages

## Purpose

Measure how often equivalent questions agree on verdict and observed value
within and across languages. Identify conflicting cases and show how many
pairs had usable evidence. See the [usage guide](../../../docs/variant-consistency.md).

## Requirements

### Requirement: Compare equivalent questions across wording and languages (R44)

The CLI SHALL measure consistency among explicitly grouped cases in the same
agent run. Keep correctness, repeat stability and variant agreement separate.
Use only already evaluated evidence and preserve existing question budgets.

#### Scenario: Explicit variant metadata

- **WHEN** a case declares `consistency: {group: annual-revenue, language: en-US}`
- **THEN** carry a stable kebab-case group ID and a language tag through suite resolution and private results. Accept two or three letter primary languages with optional script and region. Compare primary languages case-insensitively.
- **AND** reject missing, blank, malformed or unknown fields offline. Cases without metadata retain their existing behaviour and evaluator hashes.

#### Scenario: Reviewed groups and offline validation

- **WHEN** loading suites across files
- **THEN** require at least two distinct, nonblank questions in each group per agent before filters. Reject duplicates ignoring case and whitespace. Never infer membership from tags, question text or an ID suffix.
- **AND** require matching source, ordered check kinds and compatible quantitative targets, units, periods, tolerances and reference selections. Local wording, parsing locale and translated labels can differ. Require identical scope for shared history or query references apart from parsing locale and filter order. Reject mismatches with file, line and field before authentication, without printing answers.
- **AND** filtered singletons remain valid with no pairs. Never add a question to complete a filtered group.

#### Scenario: Same-language and cross-language agreement

- **GIVEN** two English paraphrases and a Spanish translation, each independently evaluated
- **WHEN** the two English variants pass and the Spanish one fails
- **THEN** count the unordered pairs once each, one matching paraphrase pair out of one and zero matching cross-language pairs out of two. Expose both group and overall totals, eligible counts, matches, rates and affected case IDs.
- **AND** two stable failures agree on verdict and remain failures. Never infer semantic equality of free text from verdict agreement.

#### Scenario: Distinct answers within tolerance

- **WHEN** three variants return EUR 100, EUR 100.00 and EUR 101 within the same tolerance
- **THEN** show all verdicts agreeing and only one of three value pairs agreeing. Compare normalised observed values exactly, independently of pass or fail. Never compare raw answer text, judge output or unscoped numbers.
- **AND** support scoped numeric checks, ranges, signed percentages, table cells and calendar intervals. Use corresponding check positions and compare a complete tuple of stable readings per variant. Different observed units or missing readings leave the value comparison unavailable. Other assertion kinds contribute verdicts only.

#### Scenario: Missing coverage and repetitions

- **WHEN** variants have unequal repetition counts or the budget runs out
- **THEN** one pair of cases contributes at most one observation to each measure. Require complete, stable, decisive attempts for verdict agreement. Exclude errors, ambiguous or skipped attempts, partial runs, unstable cases and unstarted cases. Count every selected pair in coverage.
- **AND** a fluctuating reading excludes its value comparison even when every verdict passes. Record reasons for unavailable pairs, distinguish absent value checks, and return a null rate for an empty denominator. Preserve R27 metrics and R5 aggregation.

#### Scenario: Reviewed benchmark export

- **WHEN** a reviewer supplies `benchmark export --group-paraphrases en`
- **THEN** mark both independently approved members of an original and its `-alt` pair with that language and the original ID as group. Leave lone approvals ungrouped. Reject incompatible reviewed pairs or invalid languages safely. Preserve approval requirements and existing exports without the option.

#### Scenario: Optional consistency gate and compatibility

- **WHEN** a selected pair disagrees on verdict or comparable values
- **THEN** report the affected group and case IDs. By default preserve the existing threshold decision. With `gate.fail_on_inconsistent: true` fail with exit 1 for a demonstrated disagreement even if both cases pass. Missing evidence alone cannot trigger this rule.
- **AND** preserve budget and critical rules, judge accounting and baseline comparisons of individual cases. A change to group metadata alone does not change the answer evaluator. Reuse shared references without additional reads.

#### Scenario: Private results and replay

- **WHEN** saving a grouped run and rendering it without the original suite
- **THEN** keep per-case group and language in JSON and incremental JSONL. Persist aggregate and per-group agreement, pair IDs, outcomes and unavailable reasons in JSON. Reproduce the decision offline.
- **AND** show separate paraphrase and translation counts and denominators in terminal and Markdown, flag conflicting pairs and show safe JUnit metadata. Keep raw answers, extracted values and provider messages out of default shared output. Old results without groups still render.

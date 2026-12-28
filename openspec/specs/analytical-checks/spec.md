# Analytical checks

## Purpose

Check the order, membership, position and meaning of figures in structured answers.
Require explicit evidence for ranges, changes and dates. See the [usage guide](../../../docs/analytical-evaluation.md#check-rankings-and-table-cells)
for supported formats and examples.

## Requirements

### Requirement: Deterministic analytical checks (R42)

The CLI SHALL support `ranking`, `set`, `table_cell`, `numeric_range`,
`percentage_change` and `date_interval` on evaluated answer text in version 1
suites. Run them locally before model checks. Require one unambiguous reading.
Missing or mismatched evidence fails, ambiguous evidence yields `unclear`.
Never use an expected value to choose between candidate readings.

#### Scenario: Reject invalid analytical checks offline

- **WHEN** a suite has blank or duplicate expected labels after normalisation, an empty ranking, missing table selectors, nonfinite numbers, negative tolerances, inverted bounds, an invalid change basis, invalid dates or unknown fields
- **THEN** `validate` and `run` return 2 with file, line and field before authentication
- **AND** accept ISO calendar dates as quoted strings or YAML dates, and preserve existing suite syntax

#### Scenario: Bind the correct table cell

- **GIVEN** `table_cell: {row: Spain, column: "2025", value: 720.50, abs_tol: 0.01}`
- **WHEN** a Markdown pipe table places the expected amount in a different year or market
- **THEN** fail even if the amount appears elsewhere in the answer
- **AND** use the first column as the row key unless `row_header` explicitly names another column. Support reordered columns, optional outer pipes and alignment markers. Match full labels ignoring case, accents, surrounding Markdown emphasis and whitespace differences.
- **AND** compare a single numeric cell using R24 locale disambiguation and R9 absolute or relative tolerances. An optional `unit` must accompany the amount in the cell. A unit embedded in a header is part of the header label.

#### Scenario: Ambiguous table evidence

- **WHEN** selected headers, matching rows or matching tables are duplicated, row widths are inconsistent, or a cell has multiple possible amounts
- **THEN** return `unclear`. Fail for a missing table, row, column, amount or explicitly required unit. Never borrow a value from the row key.

#### Scenario: Incorrect ranking

- **GIVEN** `ranking: [Spain, France, Italy]`
- **WHEN** the answer lists France before Spain, omits an item, repeats one or adds another
- **THEN** fail. Require an exact ordered list of whole labels after the same label normalisation as table headers.
- **AND** accept a numbered or bulleted list, a single comma-separated line, or a JSON string array. Explicit ranks must be consecutive from 1. Multiple plausible lists are unclear.

#### Scenario: Exact set and column selection

- **WHEN** `set: [Spain, France]` receives the two labels in reverse order
- **THEN** pass. Extra, missing, duplicate or substring-only members fail. Only an explicit empty array satisfies `set: []`.
- **AND** both `set` and `ranking` accept `{values: [...], column: Market}` to read one named Markdown table column in row order. Require a unique column and table. Ignore mentions outside that column.

#### Scenario: Inclusive numeric range

- **WHEN** `numeric_range: {min: 10, max: 20}` is checked against one amount
- **THEN** accept either endpoint and values between them. Fail outside the range.
- **AND** support optional R24 `scope` to bind a single amount. Conflicting readings or unresolved separators are unclear, even if a candidate is in range.
- **AND** preserve currency signs on negative amounts. Embedded identifiers, inequalities and malformed grouping cannot establish a definite amount.

#### Scenario: Signed percentage change

- **GIVEN** `percentage_change: {from_value: 80, to_value: 60, abs_tol: 0.1}`
- **WHEN** the answer gives a signed percentage
- **THEN** compare to `100 * (to_value - from_value) / from_value` using a positive starting value. Accept `-25%`, fail for `+25%`, a bare fraction or a number of percentage points. Recognise common English and Spanish decrease wording and treat conflicting signs as unclear.
- **AND** alternatively allow a direct expected `value` in percent units, mutually exclusive with the pair. Use optional `abs_tol` in percentage points, `rel_tol` as a ratio and optional R24 `scope` with implicit `%`. A missing percent sign fails. Multiple conflicting amounts are unclear.
- **AND** treat a negated change as unclear. Include values exactly on a decimal tolerance boundary for percentages and table cells.

#### Scenario: Calendar interval

- **WHEN** `date_interval: {start: "2024-02-29", end: "2024-03-31"}` is checked
- **THEN** require both exact ISO dates in that order as one interval. Accept English or Spanish connectors and a dash. Fail for reversed, missing, invalid or unrelated dates. Multiple candidate intervals are unclear.

#### Scenario: Private results and compatible reruns

- **WHEN** a suite using these checks is repeated or compared and rendered offline
- **THEN** save each assertion index, reason code and available parsed evidence in private JSON and JSONL. Keep answers and extracted values out of the terminal summary, default Markdown and JUnit.
- **AND** retain R5 aggregation and R13 absolute rules. A changed analytical check suppresses relative thresholds and metric deltas with an R27 warning. Legacy suites keep their behaviour. No judge or live service is required to exercise these checks with a scripted target.

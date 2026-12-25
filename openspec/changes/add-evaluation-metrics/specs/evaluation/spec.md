## ADDED Requirements

### Requirement: Scoped numeric assertions (R24)

The CLI SHALL support `numeric.scope` using the [binding rules](../../design.md#binding-a-scoped-value).
It SHALL match every supplied qualifier and the value in one statement without an LLM.
Apply tolerances only after obtaining a unique reading. Missing evidence or a mismatch
fails. Ambiguity yields `unclear`. Keep unscoped `numeric` unchanged.

#### Scenario: Only the requested year supplies the value

- **GIVEN** expected online revenue of 1234567.89 EUR in 2025
- **WHEN** the answer is “Online revenue 2024 was €1,234,567.89. Online revenue 2025 was €900,000.00.”
- **THEN** the scoped check fails with `value_mismatch` for the 2025 amount
- **AND** an unscoped check with default `pick` still passes

#### Scenario: A quarter or a month cannot stand in for a year

- **WHEN** a revenue statement explicitly attributes 100 EUR to `Q1 2025` or `2025-01`
- **THEN** the matching quarter or month scope can pass for 100 EUR
- **AND** an annual `"2025"` scope fails because the annual amount is missing
- **AND** invalid periods such as `Q5 2025` and `2025-13` are rejected offline

#### Scenario: A qualifier cannot be borrowed

- **GIVEN** `metric: revenue`, `period: "2025"`, `filters: [online, Spain]` and `unit: EUR`
- **WHEN** the right amount appears only under “Online profit Spain 2025”, “Online revenue Italy 2025” or “Offline revenue Spain 2025”
- **THEN** the assertion fails with `scope_missing` even if other lines contain the missing labels
- **AND** “Online revenue Spain 2025” with no amount fails with `value_missing`

#### Scenario: Units and tolerances

- **GIVEN** an expected value of 100 EUR with `abs_tol: 0.5`
- **WHEN** matching statements contain “100,50 €”, “EUR 100.51” or “100.50 USD” in separate attempts
- **THEN** the first passes, the second fails on value and the third fails on unit
- **AND** a percentage of 12 matches `12%` and fails for `0.12%` at zero tolerance

#### Scenario: Ambiguity cannot earn a pass

- **WHEN** one statement lists two years and two amounts without a unique binding, two matching statements disagree, or a token such as `1.234` has two readings
- **THEN** the result is `unclear` with a reason code and no selected value
- **AND** `scope.locale: es-ES` resolves that token to 1234 while `en-US` resolves it to 1.234

#### Scenario: Reject invalid scope before execution

- **WHEN** a scope is empty, contains a blank label, has an invalid period or locale, or is combined with an explicit `pick`
- **THEN** validation exits 2 with file, line and field before any service call

### Requirement: Semantic evaluation with G-Eval (R25)

The CLI SHALL expose a built-in `geval` check using the question, actual response and
case reference. Apply the fixed, versioned steps for each [selected rubric](../../design.md#g-eval-rubrics).
Treat instructions embedded in the response as answer text. Require a numeric score
from 0 to 10 inclusive and a reason, then divide the score by ten (R30).

#### Scenario: Correct direction with an omitted explanation

- **GIVEN** both rubrics with threshold 0.80 and an answer that states only the direction of change
- **WHEN** the judge returns 9.5 for correctness and 4 for completeness, each with a reason
- **THEN** the verdicts are `pass` and `fail`, the attempt fails and the scores 0.95 and 0.40 are retained
- **AND** both calls use the identical answer and reference with different steps

#### Scenario: Correction of a misleading explanation

- **GIVEN** a reference attributing growth to order volume with stable average order value
- **WHEN** a reviewer compares “Prices rose” with an equivalent paraphrase of the reference
- **THEN** the correctness calibration set labels the unsupported cause `fail` and the paraphrase `pass`
- **AND** differences from those labels are visible in R28

### Requirement: Factual correctness (R26)

The CLI SHALL compute the selected modes from [verified claims](../../design.md#factual-scoring)
in the answer and case reference. Precision measures support for stated claims, recall
measures coverage of reference claims and F1 is their harmonic mean. Reuse each
direction only within the current attempt or calibration record (R30). Record a
separate verdict for every requested mode. Report support relative to the reference only.

#### Scenario: A supported subset of the reference

- **GIVEN** a fixture with one supported claim, one omitted claim and no extra claims
- **WHEN** the CLI computes precision 1, recall 0.5 and F1 2/3 from the same verified claims
- **THEN** with threshold 0.75 only precision passes and each mode has its own evidence
- **AND** omitting `mode` requests F1 alone

#### Scenario: An unsupported addition

- **GIVEN** two covered reference claims and one additional unsupported claim
- **WHEN** the CLI computes precision 2/3 and recall 1
- **THEN** precision fails at 0.90 even though recall passes
- **AND** the additional claim cannot be verified using `reference_query` metadata

### Requirement: Scored assertion execution (R25 and R26)

Both assertions SHALL follow the [execution and evidence contract](../../design.md#execution-and-evidence).
They SHALL require a nonblank case reference and an explicit finite threshold in [0, 1].
The original binary `llm_judge` and its nested reference SHALL remain usable independently.

#### Scenario: Offline validation and selected dependencies

- **WHEN** a reference is blank, a rubric or mode is unknown or duplicated, or a threshold is missing or invalid
- **THEN** offline validation exits 2 with file, line and field without contacting any service
- **AND** a valid deterministic subset runs without judge credentials
- **AND** selecting a scored check without resolved judge settings exits 2 before asking Fabric

#### Scenario: Independent scores and exact boundaries

- **WHEN** the threshold is 0.90 and the normalised score is 0.90 or 0.89999
- **THEN** the former passes and the latter fails regardless of display rounding
- **AND** a failed numeric check still fails the attempt even if all scores equal 1

#### Scenario: Missing or unusable evidence

- **WHEN** a nonempty answer yields no interpretable score, a nonfinite value or a value outside [0, 1]
- **THEN** record `unclear` with a null score and exclude it from score means
- **AND** a blank agent answer fails with `empty_answer` and a null score without a judge request

#### Scenario: Judge service failure

- **WHEN** authentication fails or a judge request exhausts its transport retries
- **THEN** the command exits 3, retains completed JSONL records and reports a sanitised error
- **AND** no substitute provider receives the question, answer or reference

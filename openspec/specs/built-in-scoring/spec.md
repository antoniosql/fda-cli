# Built-in scoring

## Purpose

Measure rubric quality and factual support using a configured model, with the
[scoring rules](../../../docs/analytical-evaluation.md#score-an-explanation) implemented
locally so that each verdict can be tested independently of external frameworks.

## Requirements

### Requirement: Built-in scoring (R30)

The CLI SHALL provide the existing `geval` and `factual_correctness` checks in its
base installation. Both use the selected judge and versioned instructions. Score
thresholds apply before rounding. Evaluator changes invalidate relative comparisons.

#### Scenario: Rubric judgement

- **WHEN** a selected rubric receives a numeric score from 0 to 10 and a reason
- **THEN** divide the score by ten and apply the existing threshold, keeping the reason private
- **AND** malformed, nonfinite or out-of-range scores are unclear

#### Scenario: Support and coverage

- **WHEN** the judge extracts distinct claims and verifies each against the opposite text
- **THEN** precision counts supported answer claims over answer claims, recall counts covered reference claims over reference claims and F1 is their harmonic mean, zero when both are zero
- **AND** missing, repeated or invalid claim identifiers, empty claims and ambiguous decisions yield unclear for the affected score

#### Scenario: One set of evidence per answer

- **WHEN** a run or calibration requests multiple factual modes for one answer
- **THEN** each required direction is evaluated once per attempt, charging its requests to the first metric that needs it
- **AND** repeats, concurrent attempts and separate records never share evidence

#### Scenario: Changed evaluator

- **WHEN** the previous report used a different scorer or prompt
- **THEN** keep the report readable and skip relative rules with a warning

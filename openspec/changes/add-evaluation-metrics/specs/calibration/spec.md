## ADDED Requirements

### Requirement: Replay human-labelled answers (R28)

The CLI SHALL implement [calibration](../../design.md#calibration-and-adoption) with
`fda-cli calibrate <file> [--env-file <path>]`. Use the same scorers as `run` once per
record. Share factual evidence only within one record (R30). Hide labels and contact
only the judge. Never update a baseline, alter thresholds or use a calibration file
as an agent suite.

#### Scenario: Common evidence for all evaluators

- **GIVEN** 20 unique labelled records and three evaluators, including the R10 binary judge
- **WHEN** calibration completes
- **THEN** the result contains 60 verdicts grouped by evaluator and record ID, with actual model calls counted independently
- **AND** the evaluators receive only their usual inputs, excluding labels, other judgements and reviewer notes
- **AND** no target session is created and no agent questions are charged

#### Scenario: Invalid calibration input

- **WHEN** the file contains duplicate IDs, an invalid label, a blank reference, an unknown evaluator or an invalid threshold
- **THEN** the command exits 2 with file, line and field before contacting the judge
- **AND** an unreadable explicit environment file or unresolved judge configuration also causes exit 2 before any request

#### Scenario: Reviewed release set

- **GIVEN** the same calibration set tracked by core task 3.6
- **WHEN** the release evidence is reviewed
- **THEN** it includes at least 20 distinct, manually labelled fictional cases in English and Spanish covering correct paraphrases, omissions, unsupported explanations, wrong figures, scope errors, refusals and ambiguity
- **AND** smaller exploratory runs carry a sample-size warning and cannot satisfy this release check

### Requirement: Judge agreement and error analysis (R28)

The CLI SHALL produce private `calibration.json`, a shareable `calibration.md` and a
terminal summary. For each evaluator report the full human-by-predicted confusion matrix,
agreement, coverage, false accepts and false rejects using the
[calibration definitions](../../design.md#calibration-measures). Preserve the dataset
fingerprint, evaluator settings, counts, time and usage for paired review. Charge
shared model calls and tokens to the first factual mode that needs them, exactly once.

#### Scenario: A judge abstains on a decisive example

- **GIVEN** ten human passes, eight human failures and two human abstentions
- **WHEN** the judge returns nine passes and one failure on the human passes, six failures, one pass and one unclear on the human failures, and two unclear on the abstentions
- **THEN** agreement is 15/18, coverage is 17/18, false accepts are 1/8 and false rejects are 1/10
- **AND** both human abstentions remain visible in the matrix
- **AND** all evaluators use the same denominators for the same dataset

#### Scenario: Missing class

- **WHEN** no human-labelled failure exists
- **THEN** the false acceptance rate is unavailable with denominator zero
- **AND** the report warns about the missing class instead of displaying a perfect result

#### Scenario: Review cost and disagreements privately

- **WHEN** two evaluators disagree on a record
- **THEN** private JSON permits comparison by ID, including human label, predicted verdict, score when applicable and usage
- **AND** terminal and Markdown show aggregate counts, rates and usage without question, reference, answer or judge text
- **AND** a completed comparison exits 0 even if agreement is low, while a judge infrastructure failure exits 3 and marks the comparison incomplete

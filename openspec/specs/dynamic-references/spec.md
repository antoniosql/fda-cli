# Dynamic numeric references

## Purpose

Evaluate current figures against independently reviewed reads from SQL, DAX
and KQL. Reuse each observation across attempts and distinguish changing
data from comparable agent regressions. See the [usage guide](../../../docs/dynamic-references.md).

## Requirements

### Requirement: Dynamic SQL, DAX and KQL references (R43)

For explicitly selected scoped numeric checks the CLI SHALL obtain one independent
numeric value per named query before asking the published agent. Execute only
operator-reviewed, read-only statements from a separate catalog. Keep Fabric
transport details in adapters. The operator grants least-privilege read access.

#### Scenario: Explicit opt-in

- **WHEN** a scoped `numeric.reference` uses `{source: orders, selection: query}`
- **THEN** allow an optional authored value for stale expectation diagnostics, require finite amounts and tolerances and forbid `as_of` and `pick`
- **AND** keep version 1 suites, fixed values and R40 histories working. Never execute a suite's `reference_query`, question or answer.

#### Scenario: Offline binding and permissions

- **WHEN** validating or running selected query checks
- **THEN** require `--reference-queries FILE`, an explicit local version 1 catalog with agent, environment, identity and visibility labels, optional snapshot and named queries. Require a matching agent, run environment, source and exact R40 scope.
- **AND** reject missing or malformed bindings, untrusted destinations, embedded credentials, unresolved substitutions, unsupported statements and multiple statements before authentication with exit 2. Report safe field locations without echoing query text or values. Validation never connects.

#### Scenario: Read-only statements

- **WHEN** the catalog declares SQL, DAX or KQL
- **THEN** support a conservative subset of a single SQL SELECT, DAX EVALUATE or KQL table pipeline with scalar aggregation. Reject writes, commands, comments, external reads, plugins, interpolation and statement chaining. Accept ordinary quoted labels, identifiers and literals. Never interpolate runtime data.

#### Scenario: SQL scalar

- **WHEN** a selected SQL reference runs
- **THEN** use an optional Microsoft SQL ODBC adapter, a validated Fabric host, encrypted certificate-verified connection, read-only intent, an Entra SQL token and bounded timeouts. Close resources on all paths. Accept exactly one result set with one row and one numeric column.

#### Scenario: DAX scalar

- **WHEN** a selected DAX reference runs
- **THEN** use the Power BI workspace dataset executeQueries endpoint with a Power BI token and nulls included. Require one result, one table, one row and one numeric column. Reject error payloads even on HTTP success.

#### Scenario: KQL scalar

- **WHEN** a selected KQL reference runs
- **THEN** use the Fabric Eventhouse query endpoint with Kusto authentication and read-only request settings. Require one complete primary result with one row and one numeric column. Reject partial data, embedded errors and missing completion.

#### Scenario: Failed reference read

- **WHEN** a driver, identity, network or service fails, a deadline expires, or a query produces missing, null, non-numeric, nonfinite, ambiguous or incomplete evidence
- **THEN** fail the run with exit 3 before sending agent questions. Never substitute the author's value, a previous result or a local history. Use bounded reads and safe diagnostics without raw provider errors, queries, credentials or amounts. Do not follow HTTP redirects.

#### Scenario: Read once per selected source

- **WHEN** a run selects repeated or concurrent cases, optionally alongside local history
- **THEN** read each required source once for cases with question budget, before the first attempt. Do not read unused or filtered queries. Reuse the same result for every attempt, respect scope and tolerance, and diagnose `outdated_expectation` independently of the answer.
- **AND** compare dynamic amounts in decimal form. A zero tolerance distinguishes adjacent integers even above the exact integer range of binary floating point.

#### Scenario: Comparable snapshots

- **WHEN** comparing two runs with dynamic references
- **THEN** require matching checks, query and destination fingerprint, scope, identity, visibility, explicit snapshot and observed amount for a relative comparison. Exclude incompatible pairs and retain absolute rules. A changed value for the same query and identity produces `data_change`. A stable failure on identical evidence can produce `agent_regression`.

#### Scenario: Private evidence and offline replay

- **WHEN** saving and rendering a dynamic run
- **THEN** retain the private amount, language, fingerprint, observation time and access context in JSON and JSONL. Never persist query text or tokens. Keep values and access details out of the default terminal, Markdown and JUnit output. Reproduce the decision offline without a catalog, credential or source call.

# Judge connection

## Purpose

Let users choose a local or hosted model to evaluate answers. Keep its credentials
independent from Fabric, preserve comparable results and allow calibration without a
published agent. See the [configuration guide](../../../docs/local-evaluation.md#use-a-judge).

## Requirements

### Requirement: Independent judge connection (R29)

The CLI SHALL send judge requests only to the full `judge.endpoint` with the selected
`judge.model`. It SHALL support `chat_completions` (default) and `ollama` as wire
protocols. Only a key supplied through the optional variable named by `judge.api_key_env`
can provide bearer authentication. Fabric credentials belong solely to the agent.

#### Scenario: Selection before connection

- **WHEN** required judge settings are missing, blank, unresolved or invalid
- **THEN** a selected judge check exits 2 before any request
- **AND** offline validation and deterministic selections work without judge variables

#### Scenario: Hosted model with a dedicated credential

- **WHEN** a chat completions judge is selected with a dedicated key
- **THEN** only the configured URL receives the model, messages and bearer credential
- **AND** calibration creates no Fabric credential or target

#### Scenario: Local model without a key

- **WHEN** a native Ollama chat endpoint is configured without a key
- **THEN** use non-streaming messages without an authorization header and read the reply and token counts from the native response

#### Scenario: Optional generation settings

- **WHEN** temperature is null or explicit JSON mode is disabled
- **THEN** omit the corresponding request options, still requesting structured evidence in the prompt for scored checks
- **AND** when enabled, use the selected protocol's JSON mode only for structured checks

#### Scenario: Service isolation

- **WHEN** a request fails or the model returns an uninterpretable answer
- **THEN** retry transient failures within the budget, count all calls, leave unavailable token totals unknown and never follow a redirect or switch providers
- **AND** service failures exit 3 without exposing credentials or raw errors, while invalid judgements remain unclear

#### Scenario: Comparable judge identity

- **WHEN** a model, endpoint, protocol, effective generation setting or prompt changes
- **THEN** the judge fingerprint changes, including for binary evaluation, while key rotation leaves it unchanged
- **AND** results identify the model without storing credentials or the endpoint and previously saved reports remain readable

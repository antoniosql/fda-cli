# Change: Support Responses judges and isolate Fabric file notices

## Why

An existing judge uses the Responses API. Sending Chat Completions messages there
breaks evaluation. Fabric can also append a CSV export notice to a correct reply.
The filename can introduce extra dates and invalidate format and numeric checks.

## What Changes

- Extend R29 with the Responses protocol (R32), including automatic selection from
  the configured URL, without switching endpoints or adding a provider SDK.
- Separate a verified CSV notice from the evaluated answer in the Fabric MCP
  adapter (R33). Preserve the original text privately for auditing.

## Impact

Explicit judge protocol settings take precedence. Existing Chat Completions and
Ollama clients continue to work. Earlier reports remain readable. Review fresh
results before using them as a reference when the evaluated text has changed.

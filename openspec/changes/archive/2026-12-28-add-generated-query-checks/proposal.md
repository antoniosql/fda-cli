# Check generated SQL, DAX and KQL (R11)

## Why

The existing query assertions cannot see actual MCP query attachments. An empty
list of steps can even satisfy a negative check. A [published Fabric example](https://github.com/microsoft/vscode/issues/326376)
contains embedded query resources alongside text and CSV files, while the
earlier lab sample contained no query. Availability must be explicit.

## What Changes

Recognise generated queries in the MCP adapter. Check literal fragments in memory
with an optional language filter. Skip checks without usable evidence, expose
coverage and allow users to require it. Keep raw queries, attachments and matching
fragments out of saved evidence and shared reports. See the [scenarios](specs/generated-queries/spec.md)
and [tasks](tasks.md).

## Impact

Retain the existing suite shorthands and independent answer assertions. Never
execute a query, open a linked resource or infer a query from the answer. Preserve
single-question runs, R7, R33, R43, R44, R45 restrictions and R47 retrieval.
Document tested compatibility formats separately from live observations.

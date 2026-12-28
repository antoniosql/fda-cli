# Check structured analytical answers (R42)

## Why

An answer can mention every market in the wrong order or put the right amount under
the wrong year. Independent checks for substrings or numbers can miss both errors.
Teams also need reproducible bounds, changes and dates without model calls.

## What Changes

Add six deterministic checks to version 1 suites. Compare rankings and sets, bind
table cells by their headers, test a numeric range, check a signed percentage
change and verify a reporting interval. See the [contract](specs/analytical-checks/spec.md)
and [implementation plan](tasks.md).

## Impact

Use the evaluated answer text only. Keep existing checks, target and judge protocols,
suite version, result format, exit codes and baseline update workflow. A changed
analytical check must invalidate relative comparisons under R27. Store extracted
values only in private evidence. The checks use explicit answer formats and do not
infer missing context, run queries, read files mentioned in answers or call a model.

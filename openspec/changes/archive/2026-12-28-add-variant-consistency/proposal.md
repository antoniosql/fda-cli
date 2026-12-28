# Consistency across paraphrases and languages (R44)

## Why

The same business question can get different answers depending on its wording
or language. Repeating one case measures a different effect. Two different
figures can also pass the same tolerance.

## What Changes

Let authors mark equivalent questions in version 1 suites. Measure agreement
between distinct variants separately within and across languages. Show the
specific pairs that disagree, preserve missing coverage and allow an optional
failure rule. See the [scenarios](specs/variant-consistency/spec.md) and
[tasks](tasks.md). A reviewed benchmark can opt in when exporting approved pairs.

## Impact

Use the existing attempts, checks, references and budgets. Authors supply
translations and confirm equivalent intent. No automatic translation,
inference from case names, extra questions or judge calls during evaluation.
Keep existing suites, decision rules and offline results compatible.

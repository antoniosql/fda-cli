"""Proposed diagnostics and suggestions from failures (v0.3).

- R18: SQL/KQL sources -> a diff adding an entry (id, question, query) to the draft
  `Files/Config/draft/<type>-<name>/fewshots.json`, built from the case's `reference_query`.
- R19: semantic models -> a checklist of candidate verified answers for Prep for AI
  (the DAX tool ignores agent-level instructions; verified answers live in the model).

The route depends on `case.source` and on the `type` in `datasource.json`
(docs show both `lakehouse-tables` and `lakehouse_tables`: accept both).
"""

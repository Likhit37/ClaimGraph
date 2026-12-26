# Project status
Last updated: 2026-12-26

## Done
- Stage 0: repository, commit check, `main` protected, partner set up
- Stage 1 (26 December): data models, database tables and migration, PDF parsing, the API for claimants, policies and claims, Postgres and Neo4j in Docker, sample data with correct answers, GitHub checks
- Stage 2, early: decision rules (`app/workflow/decide.py`), the explain step (`app/workflow/explain.py`), LangGraph installed, a placeholder `investigate` step that checks nothing yet, the steps joined into one pipeline (`app/workflow/pipeline.py`), the first 10 test claims (`evaluation/cases/`), attack tests and a test report (`docs/testing/`)

## In progress
**Likhit:** review the partner's pull requests

**Partner:** pull requests 39 (PDF time limit), 44 (embeddings at upload) and 33 (extract, validate, coverage); review notes are in `docs/reviews/`

## Blocked
- Nothing

## Next
1. Partner: finish pull request 33, which also fixes M11 (a policy that ends before it starts is rejected, not reviewed)
2. Stage 2: workflow steps, the run routes, the scoring script
3. Likhit: after pull request 33, plug its three steps into the pipeline

The API runs locally. Nothing assesses a claim yet.
The partner works without Claude Code. Stage 0 is Likhit's. Stage 1 is done together. In later stages, each item goes to the owner above.

# Project status
Last updated: 2026-12-26

## Done
- Stage 0: repository, commit check, `main` protected, partner set up
- Stage 1: data models, database tables and migration, PDF parsing, Postgres and Neo4j in Docker, sample data with correct answers, shared libraries, GitHub checks, FastAPI ingestion API (`app/api/`)
- Stage 2, early: decision rules (`app/workflow/decide.py`)

## In progress
**Likhit:** review PR #32 (Stage 1 API) and PR #4 (search)

**Partner:** Stage 1 API review fixes (PR #32); PR #4 (search) ready in draft; Task 10 (extract, validate, coverage) in draft

## Blocked
- Nothing

## Next
1. Merge PR #32 to complete Stage 1
2. Stage 2: merge PR #4 (search), then workflow nodes, run routes, and first 10 test claims

The API is runnable locally; workflow execution routes are next in Stage 2.
The partner works without Claude Code. Stage 0 is Likhit's. Stage 1 is done together. In later stages, each item goes to the owner above.

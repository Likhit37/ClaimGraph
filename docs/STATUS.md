# Project status
Last updated: 2026-12-25

## Done
- Stage 0: repository, commit check, `main` protected, partner set up
- Stage 1: data models, database tables, Postgres and Neo4j in Docker, sample data with correct answers, shared libraries, GitHub checks
- Stage 2, early: decision rules (`app/workflow/decide.py`)

## In progress
**Likhit:** decide on pull request 3 (PDF parsing). Reviewed, nothing blocking

**Partner:** replace the Gemini key; database migration. Pull request 4 (search) waits for Stage 1

## Blocked
- Nothing

## Next
1. Partner: the Alembic migration (`docs/reviews/2026-12-25-pr2-database.md`)
2. Partner: PDF follow-ups and API routes. Then Stage 1 is done
3. Stage 2: embeddings, workflow, first 10 test claims

There is no runnable application yet.
The partner works without Claude Code. Stage 0 is Likhit's. Stage 1 is done together. In later stages, each item goes to the owner above.

# Project status
Last updated: 2026-12-24

## Done
- Spec, plan, working rules and beginner guide written
- Public repo created: Likhit37/ClaimGraph
- Partner cloned it and pushed branch `chore/f-setup-check`
- Commit check (gitleaks, ruff) set up (pull request 5); a fake secret was blocked
- Partner's pull request 1 approved and merged; 2 to 4 reviewed
- `main` protected: the partner's pull requests need Likhit's approval
- Docker installed on Likhit's PC; a test container ran
- Stage 1 choices recorded and data models merged (pull requests 8 and 9)
- Postgres (pgvector) and Neo4j run with Docker Compose
- Sample data: 5 claims with PDFs and correct answers in `data/samples/`
- Partner guide rewritten as a full catch-up

## In progress
**Likhit:** Stage 1: my parts done (databases, sample data)

**Partner (Abhinav):** PR #4 (`feat/task-9-hybrid-search`) updated and on hold until Stage 1 finishes; next up is the Stage 1 libraries PR and fixes to PR #2

## Blocked
- Nothing

## Next
1. Partner sets up, reads the choices and models, and comments
2. Rest of Stage 1: tables and migration, API, PDF parsing, CI

There is no runnable application yet.

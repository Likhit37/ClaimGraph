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

## In progress
**Likhit:** Stage 1: sample-data generator

**Partner:** install the commit hook; fix pull request 2 (3 and 4 on hold)

## Blocked
- Nothing

## Next
1. Partner installs the commit hook and `uv`, and reads the choices and models
2. Rest of Stage 1: database, sample data, API, PDF parsing, CI

Only the data models exist; there is no runnable application yet.

# Project status
Last updated: 2026-12-27

## Done
- Stage 0: repository, commit check, `main` protected, partner set up
- Stage 1 (26 December): data models, database tables and migration, PDF parsing, the API for claimants, policies and claims, Postgres and Neo4j in Docker, sample data with correct answers, GitHub checks
- Stage 2, early: decision rules (`app/workflow/decide.py`), the explain step (`app/workflow/explain.py`), LangGraph installed, a placeholder `investigate` step that checks nothing yet, the steps joined into one pipeline (`app/workflow/pipeline.py`), the first 10 test claims (`evaluation/cases/`), attack tests and a test report (`docs/testing/`)

## Built on 26 and 27 December, waiting to be pushed
- Stage 2 closed: scoring script and report
- Stage 3: claims in Neo4j, fraud rules, the agent loop, `GET /claims/{id}/graph`
- Stage 4: pause and resume, review and trace routes, 21 test claims
- Stage 5: demo screen, demo data loader, README, walkthrough
- 27 December: fixed a hang on a new database and 21 review findings; 21 of 21 test claims right (`evaluation/reports/2026-12-27-0802.md`)

## In progress
**Likhit:** pushing and merging that work

**Partner:** paused on `app/` by agreement; pull request 39 (PDF time limit) is left out

## Blocked
- Nothing

## Next
1. Push and merge the overnight branches
2. Start the databases from nothing on the partner's computer (a fresh clone installs and passes its tests here)
3. Each person explains their own part, then the other's
4. Tag `v1.0.0` after both approve

The system assesses a claim from upload to decision, including links between claims.
The partner works without Claude Code. Stage 0 is Likhit's. Stage 1 is done together. In later stages, each item goes to the owner above.

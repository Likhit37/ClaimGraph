# Project status
Last updated: 2026-12-26

## Done
- Stage 0: repository, commit check, `main` protected, partner set up
- Stage 1 (26 December): data models, database tables and migration, PDF parsing, the API for claimants, policies and claims, Postgres and Neo4j in Docker, sample data with correct answers, GitHub checks
- Stage 2, early: decision rules (`app/workflow/decide.py`), the explain step (`app/workflow/explain.py`), LangGraph installed, a placeholder `investigate` step that checks nothing yet, the steps joined into one pipeline (`app/workflow/pipeline.py`), the first 10 test claims (`evaluation/cases/`), attack tests and a test report (`docs/testing/`)

## In progress
**Likhit:** Stages 3 to 5 with Claude Code (scoring report, fraud checks, human review, demo screen)

**Partner:** paused on `app/` by agreement; pull request 39 (PDF time limit) is left out

## Blocked
- Nothing

## Next
1. Scoring script and first report
2. Stage 3: Neo4j, fraud checks, agent loop
3. Stage 4: human review, trace and graph routes
4. Stage 5: demo screen and README

The API runs locally. It assesses a claim from upload to decision; links between claims are not checked yet.
The partner works without Claude Code. Stage 0 is Likhit's. Stage 1 is done together. In later stages, each item goes to the owner above.

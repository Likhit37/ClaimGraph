# Project status
Last updated: 2026-12-27

## Done
- Stage 0: repository, commit check, `main` protected, partner set up
- Stage 1 (26 December): data models, database tables and migration, PDF parsing, the API for claimants, policies and claims, Postgres and Neo4j in Docker, sample data with correct answers, GitHub checks
- Stage 2: decision rules, the explain step, the pipeline, the first 10 test claims, attack tests, scoring script and report
- Stage 3: claims in Neo4j, fraud rules, the agent loop, `GET /claims/{id}/graph`
- Stage 4: pause and resume, review and trace routes, 21 test claims
- Stage 5: demo screen, demo data loader, README, walkthrough
- 27 December: fixed a hang on a new database and 21 review findings; 21 of 21 test claims right (`evaluation/reports/2026-12-27-0802.md`)

## In progress
**Likhit:** nothing

**Partner:** paused on `app/` by agreement; pull request 39 (PDF time limit) is left out. Reviewed again on 28 December: the new code works, but `main` must be merged into it (`docs/reviews/2026-12-28-pr39-fourth.md`)

## Blocked
- Nothing

## Next
1. Start the databases from nothing on the partner's computer (a fresh clone installs and passes its tests here)
2. Each person explains their own part, then the other's
3. Tag `v1.0.0` after both approve

The system assesses a claim from upload to decision, including links between claims.
The partner works without Claude Code. Stage 0 is Likhit's. Stage 1 is done together. In later stages, each item goes to the owner above.

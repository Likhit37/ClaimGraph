# Rerunning the attack tests

The report is `2026-12-26-report.md`. The tests live in `tests/adversarial/`. They fail on purpose where the project has a defect, so they are skipped by the normal `uv run pytest` and by CI.

## Once: make a settings file for the test databases

Save this as `qa.env` **outside the repository** and choose your own values. Do not reuse your `.env`.

```
POSTGRES_PASSWORD=pick-one
NEO4J_PASSWORD=pick-another-long-one
API_BEARER_TOKEN=any-test-token
QA_DATABASE_URL=postgresql+psycopg://postgres:pick-one@127.0.0.1:55432/claimgraph
```

The password is fixed when the test volume is first made. If you lose it, change `claimgraph-qa` below to a new name.

## Start the test database and run

```
docker compose -p claimgraph-qa --env-file <path>/qa.env -f docker-compose.yml -f tests/adversarial/docker-compose.qa.yml up -d --wait postgres
```

```
uv run python tests/adversarial/run.py <path>/qa.env
```

One file or one test: add the file, then `-k name`. A full run takes about four minutes.

Stop it afterwards (this keeps the data):

```
docker compose -p claimgraph-qa stop
```

## What keeps your data safe

- The tests refuse a database on port 5432.
- The project name `claimgraph-qa` gives separate containers and volumes.
- Each run makes a new empty database (`qa_<time>`) and deletes nothing.

## Unmerged code

`test_draft_pipeline.py` reads pull request 33 (commit `246379e`) straight from git. Once a file is merged, the real file is used. If the draft gets new commits, update the commit id in `tests/adversarial/drafts.py`. `test_draft_explain.py` now tests the merged explain step.

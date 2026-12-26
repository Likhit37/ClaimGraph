# ClaimGraph

An advisory system for motor insurance claims, using synthetic data only. `SPEC.md` says what it will do, and `CONCEPTS.md` explains it for beginners. Joining the project? Start with `docs/PARTNER_GUIDE.md`.

**Status:** Stage 1 is done: the API stores claimants, policies and claims with their documents (`app/api/`). Nothing assesses a claim yet. Also working are the data models (`app/schemas/`), the database table definitions and the migration that creates them (`app/db/`, `migrations/`), PDF reading and chunking (`app/retrieval/`), their tests, the decision rules (`app/workflow/decide.py`), the explain step (`app/workflow/explain.py`), the local databases, a sample-data generator and a check that runs before each commit.

## Set up the project

Install [uv](https://docs.astral.sh/uv/), then:

```
uv sync
```

## Set up the commit check (once per clone)

With `uv`:

```
uv tool install pre-commit
pre-commit install
```

Or with `pip`:

```
python -m pip install pre-commit
python -m pre_commit install
```

On Windows, if `python` is not found, type `py` instead.

The first run downloads the checkers, so it needs internet and takes a few minutes.

After that, every `git commit`:

- runs `gitleaks`, which refuses the commit if it finds a secret
- runs `ruff` on changed Python files

## Start the databases

Needs Docker Desktop running. Make your private settings file once, then edit the passwords in it (at least 8 characters):

```
cp .env.example .env
```

Start both databases, wait until they are ready, and stop them again:

```
docker compose up -d --wait
docker compose stop
```

The passwords are fixed when the databases are first created. Changing `.env` later does not change them.

Create the tables, with the databases running. Run it again after pulling a new migration:

```
uv run --env-file .env alembic upgrade head
```

## Sample data

```
uv run python -m data.generator
```

Writes five made-up claims to `data/samples/` to develop against, and ten test claims to `evaluation/cases/` to score against: claimants, policies and claims as JSON, their PDFs, and the correct answers in `expected.json`. Nothing scores the test claims yet.

## Lint and test

GitHub runs the tests, the lint check and a secret scan on every pull request.

```
uv run pytest
pre-commit run --all-files
```

The first runs the tests. The second runs `ruff` on all Python files; `gitleaks` only looks at staged changes.

## Run the API

With the databases running and migrations applied, and `API_BEARER_TOKEN` in `.env` set to a value of your own:

```
uv run --env-file .env uvicorn app.api.main:app --reload
```

Check `GET http://127.0.0.1:8000/health` to verify the server is up.

# Review of pull request 2: database tables

2026-12-25. Reviewed with Claude Code for Likhit, at commit `72e27b1`. **Approved and merged.** No comment was posted on GitHub, so this file is the feedback.

## What held up
- The four requested fixes are in: one copy of `session.py`, no default password, a clear error when `DATABASE_URL` is missing, sorted imports.
- 60 tests, lint and the secret scan pass.
- In a throwaway Postgres 17 with `pgvector`, the tables match `SPEC.md` section 4. Only two automatic names differ.
- The sample claimants, policies and claims were saved and read back.

## Next task: the Alembic migration
This is the partner's, in a pull request of its own. Nothing creates the tables until it exists.

Steps 2 to 8 were followed from start to finish on a throwaway database on 2026-12-25: all eight tables were created, removed and created again.

Without the steps below, three things go wrong: the generated file does not import `pgvector`, nothing switches on the `vector` extension, and the generated files fail the lint check on GitHub.

1. Start from an updated `main`, with `docker compose up -d --wait` done and no ClaimGraph tables in the database.
2. `uv run alembic init migrations`
3. Replace `migrations/env.py` with the file at the end of this page.
4. In `alembic.ini`, delete the line `sqlalchemy.url = driver://user:pass@localhost/dbname`. Under `[post_write_hooks]` add:
   ```
   hooks = ruff
   ruff.type = exec
   ruff.executable = uvx
   ruff.options = ruff@0.17.8 check --fix REVISION_SCRIPT_FILENAME
   ```
5. `uv run --env-file .env alembic revision --autogenerate -m "initial schema"`
6. In the new file under `migrations/versions/`, add this as the first line inside `upgrade()`:
   ```python
   op.execute("CREATE EXTENSION IF NOT EXISTS vector")
   ```
   Check that the file has 8 `op.create_table` calls.
7. Run each of these with `uv run --env-file .env alembic` in front: `upgrade head`, `downgrade base`, `upgrade head`, `check`.
8. `uv run pytest` and `pre-commit run --all-files`, then commit `alembic.ini` and `migrations/`.

Good to know: `alembic check` does not notice a changed `CHECK` rule, default or generated column. Write those changes by hand. GitHub does not run migrations yet.

## Watch out for when building the API
| What | Why it matters |
|---|---|
| Saving a claimant, policy and claim in one `commit()` fails | The tables have no `relationship()`, so SQLAlchemy may save the claim first. Call `db.flush()` after the claimant and after the policy |
| `SessionLocal` has `autoflush=False` | A search does not see rows you added but have not flushed. Flush before checking for duplicates |
| Importing `app.db.session` needs `DATABASE_URL` | GitHub sets none, so the first API test will fail there. Set a dummy value in `tests/conftest.py` |
| Search filters on `documents.policy_id` (pull request 4) | Set it on every policy document, or search will not find it. Never set it on a claim document |
| The sample JSON has `document` and `documents` fields | They are not columns. Turn each file into a row in `documents` |

Later, when the LangGraph checkpointer adds its own tables (Stage 4), tell Alembic to ignore them in `env.py` (`include_object`), or it will propose deleting them.

## Small things, for the next pull request
- Update your lines in `docs/STATUS.md`.
- In the pull request description, say what to check, and close the code block.
- Add an `AI_USAGE.md` entry if AI helped.
- Commit with your GitHub noreply address (`docs/PARTNER_GUIDE.md`, step 3). The repository is public.

## `migrations/env.py`
```python
import os
from logging.config import fileConfig

from alembic import context
from pgvector.sqlalchemy import Vector
from sqlalchemy import create_engine, pool

# Import only the models: app.db.session builds an engine when imported.
from app.db.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Run: uv run --env-file .env alembic ..."
        )
    return url


def render_item(type_, obj, autogen_context):
    """Add the pgvector import to any revision that uses a vector column."""
    if type_ == "type" and isinstance(obj, Vector):
        autogen_context.imports.add("import pgvector.sqlalchemy")
    return False


def run_migrations_offline() -> None:
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        render_item=render_item,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Not config.set_main_option: a "%" in the URL breaks alembic.ini parsing.
    connectable = create_engine(get_url(), poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_item=render_item,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

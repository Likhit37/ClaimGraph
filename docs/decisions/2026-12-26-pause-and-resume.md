# Pausing for a person

Date: 2026-12-26. Code: `app/workflow/pipeline.py`, `app/workflow/checkpoints.py`, `app/api/review.py`.

| Choice | Why | Other option |
|---|---|---|
| LangGraph `interrupt` with the Postgres checkpointer | From `SPEC.md`; a paused run survives a restart | A status column only: simpler, but the workflow could not carry on |
| The checkpointer makes its own tables (`setup()`) | The library owns their shape and updates it | Copy them into an Alembic migration |
| Only our own listed types are rebuilt from a saved state | A changed database row cannot make the program load anything else | Allow any type |
| The review route builds the graph with steps that refuse to run | Proves the answer resumes the run rather than starting it again; needs no model key | Build the real steps |
| The system's recommendation is kept beside the person's answer | Shows both what was advised and what was decided | Overwrite it |
| The run's row is locked while answering | Two reviewers cannot both answer one run | No lock |

**A hang we found and fixed (2026-12-27).** Making the tables builds an index "concurrently", which makes Postgres wait for every open transaction. The request that started the first run still had one open, and could not close it until the run ended, so both waited for ever. Now the request closes its session before the run starts, the review route makes the tables before it locks a row, and table setup gives up after 30 seconds. The tests in `tests/test_checkpoints.py` run this on a new database.

Limits: saved states are never cleared out. They hold claim facts, in the same database as the claims. If the database failed between resuming and saving the answer, the run would stay "awaiting review" and could not be answered.

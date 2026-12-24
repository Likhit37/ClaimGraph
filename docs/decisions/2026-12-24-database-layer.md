# Database layer: SQLAlchemy with Alembic

Date: 2026-12-24. Decided by: Likhit. Partner's agreement: pending.

## Choice
Describe tables with SQLAlchemy and change the database only through Alembic migrations.

## Options considered
1. **SQLAlchemy with Alembic (chosen):** tables written in Python, with a recorded history of every change.
2. **Plain SQL files:** closest to `SPEC.md`, but we would track changes by hand.
3. **SQLAlchemy `create_all`:** can create new tables but cannot change existing ones.

## What this means
- The first migration must also run `CREATE EXTENSION IF NOT EXISTS vector`.
- Migrations go in their own small pull request.
- Not built yet.

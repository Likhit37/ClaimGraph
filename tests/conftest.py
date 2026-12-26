import os

# app.db.session builds an engine on import and requires DATABASE_URL.
# CI has no database, so set a dummy value before any test imports it.
os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://postgres:test@localhost:5432/claimgraph"
)
os.environ.setdefault("API_BEARER_TOKEN", "test-token")

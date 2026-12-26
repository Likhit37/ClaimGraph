import os

# app.db.session builds an engine on import and requires DATABASE_URL.
# CI has no database, so set a dummy value before any test imports it.
os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://postgres:test@localhost:5432/claimgraph"
)
os.environ.setdefault("API_BEARER_TOKEN", "test-token")

# No test may call the real model. A key left in the terminal (for example by
# `uv run --env-file .env`) would otherwise reach the code under test, and any
# server the attack tests start.
for name in ("GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_EMBEDDING_MODEL"):
    os.environ.pop(name, None)

# LangGraph brings LangSmith, which would send each run to an online service.
for name in [n for n in os.environ if n.startswith(("LANGSMITH_", "LANGCHAIN_"))]:
    os.environ.pop(name)

# How AI was used

Each entry says what AI did, what we decided or changed, and what went wrong.

## 2026-12-23 to 24 · Likhit · Planning and setup
- **Tool:** Claude (chat)
- **AI did:** proposed the project; wrote `SPEC.md`, `PLAN.md`, `CLAUDE.md` and `CONCEPTS.md`; gave the Git setup commands
- **We decided:** to build ClaimGraph, as a two-person project
- **Mistakes and how they were caught:**
  - The first design's graph needed phone and bank details the database did not store. Found on a second review; added a `claimants` table.
  - Setup commands did not check the project folder existed, so Git started a repository in the home folder. Caught from the terminal output before anything was committed.

## 2026-12-24 · Likhit · Stage 0 setup
- **Tool:** Claude Code
- **AI did:** checked Stage 0 against the repo and GitHub; added the commit hook, `.env.example`, ignore entries, Git names, README, journal and decision record; tested the hook with a fake token; later reviewed the partner's pull requests, protected `main` and installed Docker, each after approval
- **We decided:** to approve the plan as proposed, including using `pre-commit`
- **Mistakes and how they were caught:** AI first said each person merges their own approved pull request. `CLAUDE.md` says the reviewer merges; AI corrected this when checking again.

## 2026-12-24 · Likhit · Stage 1: choices and data models
- **Tool:** Claude Code
- **AI did:** wrote the decision records, set up `uv`, checked current Gemini model names in Google's documentation; drafted the data models and their tests, and merged them at Likhit's request
- **We decided:** `uv`, Gemini free tier, 768-dimension embeddings, SQLAlchemy with Alembic, no paid services
- **Mistakes and how they were caught:** two style points in a test, caught by the commit check

## 2026-12-24 · Likhit · Stage 1: reviews, databases
- **Tool:** Claude Code
- **AI did:** posted review changes on the partner's pull requests; wrote and tested `docker-compose.yml`
- **We decided:** to approve the plan as proposed
- **Mistakes and how they were caught:** a command too complex for the safety check to read; it was split into simpler steps

## 2026-12-24 · Likhit · Stage 1: sample data
- **Tool:** Claude Code
- **AI did:** wrote the generator, its tests and the sample files
- **We decided:** the five cases and the two PDF libraries, as proposed in the approved plan
- **Mistakes and how they were caught:** two style errors, caught by the commit check

## 2026-12-24 · Likhit · Local databases and partner guide
- **Tool:** Claude Code
- **AI did:** created `.env` with random passwords it never displayed, started the databases, rewrote the partner guide and updated other docs
- **We decided:** that the guide should assume the reader has seen nothing so far
- **Mistakes and how they were caught:** stopping the databases had force-killed Neo4j; noticed from the exit code during testing and fixed

## 2026-12-24 · Likhit · Overnight work
- **Tool:** Claude Code, working alone under Likhit's approval until morning
- **AI did:** reviewed the partner's pull requests; merged one; added GitHub checks, a secret rule, the PDF library choice and the decision rules; updated the docs
- **We decided:** Likhit delegated approvals overnight. The choices made are listed in `docs/journal/2026-12-24-likhit-overnight.md` for review
- **Mistakes and how they were caught:** one string the linter refused, caught by the commit check

## 2026-12-25 · Likhit · Reviews of pull requests 2 and 3
- **Tool:** Claude Code, with several AI reviewers working in parallel
- **AI did:** tested the Gemini key, ran both pull requests against throwaway databases, tried to break them, rehearsed the database migration and wrote the review notes
- **We decided:** to approve and merge pull requests 2 and 3 (pull request 4 needs changes), and to keep feedback in files instead of public comments
- **Mistakes and how they were caught:** a suggested test did not exercise its fix; running it showed this
### 2026-12-25 — Stage 1 FastAPI Ingestion API (eat/stage-1-api) — Abhinav
- **Tools used:** Gemini (implementation guidance, test design, and review-item verification).
- **What was done:**
  - Built constant-time bearer token auth (hmac.compare_digest against API_BEARER_TOKEN) in pp/api/auth.py using Annotated[..., Depends(...)].
  - Implemented GET /health, POST /claimants, POST /policies (documents.policy_id only), and POST /claims (documents.claim_id only) in pp/api/main.py with explicit db.flush() before child inserts.
  - Added PDF guardrails (MAX_PDF_BYTES = 10 MB, MAX_PDF_PAGES = 100, MAX_PDF_CHARS = 500_000, 	otal_pages/missing_pages, rejecting empty/unreadable/encrypted PDFs).
  - Added 	ests/conftest.py and 	ests/test_api.py; resolved Ruff B008 warnings.
- **Verification:** uv run pytest (67 passed) and uvx pre-commit run --all-files (gitleaks, uff) passed locally.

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

## 2026-12-24 · Abhinav · Stage 2 prep: PR #4 review fixes
- **Tool:** Gemini (chat)
- **AI did:** helped merge `origin/main`, remove `requirements.txt`, switch `app/retrieval/embeddings.py` to `GeminiEmbedder` (`batchEmbedContents`, 768 dims, prefixes, `429` retries), switch `full_text_search()` to OR `tsquery`, clean up `tests/test_search.py`, and debug Git, `uv`, Ruff, and smoke-test errors
- **We decided:** keep `pyproject.toml` and `uv.lock` untouched on this branch (libraries go in the separate Stage 1 PR), verify `gemini-embedding-2` with a local gitignored `.env` key, and keep PR #4 on hold until Stage 1 finishes
- **Mistakes and how they were caught:**
  - Commit `02a7439` left edited files unstaged; caught in review and verified with `git status` and `git diff --name-status origin/main...HEAD`
  - `git merge` opened Vim without `-m`; finished cleanly in a fresh terminal with `git commit -m`
  - `uv run --with ... pytest` bypassed the overlay env; switched to `python -m pytest`
  - Ruff flagged two `TRY004` errors (`ValueError` after `isinstance` checks); changed to `TypeError`
  - First smoke tests returned HTTP `400` (`API_KEY_INVALID`) because `.env` was empty while `$env:GEMINI_API_KEY` still held the placeholder; fixed by saving a local key to `.env`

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

### 2026-12-25 — PR #4 Hybrid Search Review Fixes (`feat/task-9-hybrid-search`) — Abhinav
- **Tools used:** Gemini (review-item implementation, retry/batching test design, and merge-conflict resolution).
- **What was done:**
  - Added 100-text batching and 5xx/`httpx.TransportError` retry handling (`MAX_WAIT = 60.0`) in `app/retrieval/embeddings.py`.
  - Added `AND d.claim_id IS NULL` to policy search queries in `app/retrieval/search.py` to exclude claim documents.
  - Added 4 limit/retry tests in `tests/test_embedding_limits.py` and updated `tests/test_search_integration.py`.
- **Verification:** `uv run pytest` (73 passed, 1 skipped) and `uvx pre-commit run --all-files` (`gitleaks`, `ruff`) passed locally.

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

## 2026-12-25 · Abhinav · PR #4 hybrid search review fixes
- **Tool:** Gemini
- **AI did:** helped implement 100-text batching, 5xx/`httpx.TransportError` retries, `AND d.claim_id IS NULL` filtering, and retry/limit tests in `app/retrieval/` and `tests/`
- **We decided:** cap retry backoff at `MAX_WAIT = 60.0`, batch `embed_texts()` at 100 items, and exclude claim documents from policy clause search
- **Mistakes and how they were caught:** initial search queries did not filter `d.claim_id IS NULL` and retries missed 5xx/transport errors; caught in Likhit's PR #4 review (`docs/reviews/2026-12-25-pr4-search.md`)

## 2026-12-26 · Abhinav · Stage 1 FastAPI ingestion API
- **Tool:** Gemini
- **AI did:** helped write `app/api/auth.py`, `app/api/main.py`, `tests/conftest.py`, and `tests/test_api.py`, and fixed the `async def` + sync DB deadlock found in review
- **We decided:** use constant-time bearer auth, enforce PDF size/page/character limits at upload, flush before child inserts, and run sync DB routes as plain `def` so FastAPI uses its threadpool
- **Mistakes and how they were caught:** `async def` routes with a sync SQLAlchemy session hung under concurrent duplicate uploads (caught by Likhit's PR #32 review); PowerShell double-quoted here-strings mangled backtick escapes in `AI_USAGE.md` (fixed with single-quoted here-strings)

## 2026-12-26 · Likhit · Finishing Stage 1
- **Tool:** Claude Code
- **AI did:** reviewed and ran pull requests 32 and 33, posted the review of 32 when asked, checked the fix, and ran the Stage 1 test on `main`
- **We decided:** to merge pull request 32 after the fix, and to leave 4 and 33 as drafts
- **Mistakes and how they were caught:** a status update on our side made pull request 32 unmergeable; GitHub showed the conflict and the wording was matched

## 2026-12-26 · Abhinav · PR #33 extract, validate, coverage nodes
- **Tool:** Gemini
- **AI did:** helped build `app/workflow/llm.py`, `extract.py`, `validate.py`, `coverage.py`, `adapters.py`, and their offline tests, then applied all PR #33 review fixes
- **We decided:** search policy clauses using the claim record's `policy_id` (flagging document mismatches), escape `<`, `>`, `&`, and quotes in prompts, keep user-facing problems short and plain, and catch all step errors so runs fall back to `review`
- **Mistakes and how they were caught:** initial `coverage_node` trusted the document's `policy_id`, prompts did not escape XML tags or specify digit-only amounts, and non-`LLMError` exceptions escaped the nodes; caught by Likhit's review (`docs/reviews/2026-12-26-pr33-nodes.md`)

## 2026-12-26 · Likhit · Test claims and the explain step
- **Tool:** Claude Code, with AI reviewers working in parallel
- **AI did:** fixed repeated reasons, wrote 10 test claims with their answers, drafted the explain step and had it reviewed
- **We decided:** Likhit joins the workflow steps later; the explain step waits for a decision
- **Mistakes and how they were caught:** the check on the model's rewording accepted reversed meanings, and one test claim had a repair estimate for a missing car; both found by the AI reviewers before merging

## 2026-12-26 · Abhinav · API hardening follow-up (`fix/api-hardening`)
- **Tool:** Gemini
- **AI did:** helped add byte-safe bearer token comparison, strict input/amount/date validation, filename basename sanitization, and hardening tests (`401`, `400`, `413`, `409`, rollback, real-DB)
- **We decided:** reject NUL bytes, empty/overlong IDs, negative/huge amounts, and inverted policy dates with `400`, strip upload paths to a length-capped basename, and compare bearer tokens as UTF-8 bytes
- **Mistakes and how they were caught:** initial Stage 1 API tests did not assert rollback or `401` across all routes; caught in Likhit's PR #32 review (`docs/reviews/2026-12-26-pr32-api.md`)

## 2026-12-26 · Abhinav · Subprocess PDF parse timeout (`fix/pdf-parse-timeout`)
- **Tool:** Gemini
- **AI did:** helped add `parse_pdf_bytes_with_timeout` using `multiprocessing` (`spawn` + `Pipe.poll`), wired `408 Request Timeout` handling into `app/api/main.py`, and wrote `tests/test_pdf_timeout.py`
- **We decided:** isolate `pypdf` parsing in a spawned child process with a 15s default timeout and terminate/kill stalled workers so slow or malformed PDFs cannot stall API threads
- **Mistakes and how they were caught:** using `proc.join(timeout)` before `Pipe.recv()` can deadlock on large PDFs; avoided by polling the pipe with the timeout first

## 2026-12-26 · Likhit · Testing report and the explain step without a model
- **Tool:** Claude Code, with AI testers and reviewers
- **AI did:** attacked the API, PDF handling, rules and drafts and wrote the report (`docs/testing/`); rewrote the explain step without a model
- **We decided:** the explain step uses no model, because a rewording could reverse a reason
- **Mistakes and how they were caught:** a first rerun of the attack tests also ran the project's own tests with the wrong settings and three of those failed; running them on their own showed all 86 pass
- **Also caught:** after the attack tests were merged, the lint check failed on the partner's pull request 4, because one test imports code that was not on `main` yet. Seen in the failed GitHub check and fixed in `pyproject.toml`

## 2026-12-26 · Likhit · Decision rule fixes
- **Tool:** Claude Code
- **AI did:** wrote failing tests for M3 and M8, fixed both in `app/workflow/decide.py`, and put the fact check in one function
- **We decided:** which three facts identify a claim, and that only vehicle numbers are compared loosely
- **Mistakes and how they were caught:** the first idea changed only the decision rules; reading pull request 33 showed its validate step would still have flagged the vehicle number
- **Also caught:** the first fix let two vehicle numbers made only of dashes match each other and be approved; a separate AI reviewer found it before the merge

## 2026-12-26 · Likhit · Reviews of pull requests 38, 39 and 33
- **Tool:** Claude Code, with AI reviewers and a second one checking their findings
- **AI did:** ran each pull request, tried to break it and wrote the notes in `docs/reviews/`
- **We decided:** notes only, no comments on GitHub
- **Mistakes and how they were caught:** the first reviews missed that pull request 33 would undo the vehicle number fix; the checking reviewer found it

## 2026-12-26 · Likhit · Review of pull request 44
- **Tool:** Claude Code, with an AI reviewer and a second one checking it
- **AI did:** ran the pull request against a stand-in embedding service and wrote `docs/reviews/2026-12-26-pr44-embed-on-upload.md`; made the tests ignore Gemini settings
- **We decided:** notes only, no comments on GitHub
- **Mistakes and how they were caught:** the second reviewer was told never to call the real service, but its test servers did 15 times, with a made-up key and made-up text; its block covered the tests but not the servers they start. It reported this itself and the server logs confirmed it

## 2026-12-26 · Abhinav · PR #38 review fixes (`fix/api-hardening`)
- **Tool:** Gemini (Antigravity)
- **AI did:** restored `AI_USAGE.md` conflict state and resolved the merge with `main` keeping every entry from both sides; restored `WWW-Authenticate: Bearer` on both `401` responses; rejected lone surrogates via UTF-8 encode checks and amounts with exponent `< -2` (normalizing zero to `Decimal("0.00")`) with `400`; added offline tests for headers, surrogates, decimal precision, `POST /claims` bad inputs, policy/claim rollbacks, and PDF page/character limits
- **We decided:** keep PR #38 focused on the five "Fix before merging" items in `docs/reviews/2026-12-26-pr38-api-hardening.md`, check `value.as_tuple().exponent < -2` instead of `normalize()` so high-precision values are never silently rounded, and keep length checks before UTF-8 encoding so huge inputs fail fast
- **Mistakes and how they were caught:** PR #38 dropped `WWW-Authenticate: Bearer`, allowed lone surrogates such as `\ud800`, accepted >2-decimal amounts and `1e-20000`, and missed offline tests for claim validation, policy/claim rollbacks, and page/character limits; caught in Likhit's review (`docs/reviews/2026-12-26-pr38-api-hardening.md`). A prior PowerShell copy-paste error had emptied `AI_USAGE.md` mid-merge; restored with `git checkout -m -- AI_USAGE.md`

## 2026-12-26 · Likhit · Second review of pull request 39
- **Tool:** Claude Code, with one AI reviewer trying to break it
- **AI did:** ran the tests and attack tests, tried to wedge the parser processes and tried the merge with `main`
- **We decided:** notes only, no comments on GitHub
- **Mistakes and how they were caught:** none found

## 2026-12-26 · Likhit · Adding LangGraph
- **Tool:** Claude Code
- **AI did:** added `langgraph`, checked the licences of what came with it and checked an unfamiliar package name against outside sources
- **We decided:** to use LangGraph and not the online tracing service
- **Mistakes and how they were caught:** none found

## 2026-12-26 · Likhit · Investigate placeholder
- **Tool:** Claude Code
- **AI did:** wrote the placeholder step and its tests
- **We decided:** it returns an empty report, as `PLAN.md` says for Stage 2
- **Mistakes and how they were caught:** none found

## 2026-12-26 · Likhit · Joining the workflow steps
- **Tool:** Claude Code
- **AI did:** wrote the pipeline and its tests, and tried it with pull request 33's steps and a fake model on the 10 test claims (10 of 10 as expected)
- **We decided:** pass the unmerged steps in, and say on every decision that links were not checked
- **Mistakes and how they were caught:** none found

## 2026-12-26 · Likhit · Re-reviews of pull requests 39 and 44
- **Tool:** Claude Code, with one AI reviewer for each pull request
- **AI did:** ran the tests and attack tests, ran real servers with a fake embedding service, tried both merges
- **We decided:** notes only, no comments on GitHub
- **Mistakes and how they were caught:** a reviewer expected a failing test to break `main` on GitHub too; its log showed it passes on Linux and fails only on Windows

## 2026-12-26 · Abhinav · PR #39 review fixes (`fix/pdf-parse-timeout`)
- **Tool:** Gemini (Antigravity)
- **AI did:** merged `main` keeping every `AI_USAGE.md` entry; replaced per-upload subprocess spawning with a bounded 4-worker persistent process pool (`_PDFWorkerPool`) with a parent-death guard pipe watchdog; parsed all PDFs before the first DB statement; added `MAX_CLAIM_FILES = 20` and a shared per-request deadline; returned `503` for parser crashes/pool exhaustion/startup failures and `400` (instead of `408`) for parse timeouts with clean user-facing messages free of library class names; updated and expanded `tests/test_pdf_timeout.py` including a 100-concurrent-claims stress test
- **We decided:** parse all files before touching the DB session, cap persistent parser workers at 4 with lazy spawn and deadline wait, return `400` on parse timeout and `503` on parser unavailability, and keep the worker guard-pipe watchdog so killed servers do not leave orphaned parser processes
- **Mistakes and how they were caught:** spawning a fresh Python process per file while holding an open DB connection after `db.flush()` exhausted the 15-connection pool under 100 concurrent uploads (25 errors in 50s); caught in Likhit's review (`docs/reviews/2026-12-26-pr39-pdf-timeout.md`)

## 2026-12-26 · Abhinav · PR #39 merge with `origin/main` after PR #38 (`fix/pdf-parse-timeout`)
- **Tool:** Gemini (Antigravity)
- **AI did:** merged `origin/main` (`ebe7bad`, containing PR #38) into `fix/pdf-parse-timeout`, resolved `app/api/main.py` (keeping both sides' settings/checks, wiring `_safe_filename` into `_parse_pdf_upload`, dropping `BytesIO`), preserved every entry in `AI_USAGE.md` and `docs/journal/2026-12-26-abhinav.md`, updated PDF-parse-failure assertions in `tests/test_api_hardening.py` to check `added == []` / `flushed == 0` / `committed == 0` (since parse failures no longer open a DB transaction), and ran the real QA Postgres adversarial tests
- **We decided:** with Abhinav's approval, update only the parse-failure assertions in `tests/test_api_hardening.py` while keeping `rolled_back` assertions for `409` `IntegrityError`, and use a throwaway `qa.env` outside the repo for the QA Postgres checks
- **Mistakes and how they were caught:** after merging PR #38 into PR #39, five tests in `tests/test_api_hardening.py` assumed `db.rollback()` ran on PDF parse failures because `db.flush()` used to precede parsing; caught by reviewing the merge before editing and verified with `uv run pytest` and the real QA Postgres adversarial tests

## 2026-12-26 · Abhinav · PR #39 second-review fixes (`fix/pdf-parse-timeout`)
- **Tool:** Gemini (Antigravity)
- **AI did:** merged `origin/main` (`ce80231`) keeping every `AI_USAGE.md` entry; separated queue wait (`DEFAULT_QUEUE_WAIT_SECONDS = 5.0`) and queue capacity (`DEFAULT_MAX_WAITING = 64`) from the parse timer so waiting starts its own `503` clock and parsing only starts after a worker is ready; made `/health` `async def` so queued uploads never block health checks; fixed the two Windows test issues (`OpenProcess` + `GetExitCodeProcess` instead of `os.kill(pid, 0)`, and cached parse result in the shared-deadline test); added pool wait-timeout and queue-limit tests
- **We decided:** cap waiters at 64 (above the 40-thread FastAPI default pool so 100 ordinary claims still return `201`) and switch `/health` to `async def` so health stays instant under slow-upload load
- **Mistakes and how they were caught:** a single deadline previously covered queueing, worker spawning, and parsing, causing queued good files to return `400` and kill healthy workers; `os.kill(pid, 0)` sent a console signal on Windows and the 1 s deadline test was too tight for Windows process startup. Caught in `docs/reviews/2026-12-26-pr39-second.md`

## 2026-12-26 · Abhinav · PR #39 third-review fixes (`fix/pdf-parse-timeout`)
- **Tool:** Gemini (Antigravity)
- **AI did:** merged `origin/main` (`91becd7`) keeping every `AI_USAGE.md` entry; lowered `DEFAULT_MAX_WAITING` to `16` (below uvicorn's ~40-thread pool so `POST /claimants` stays responsive under slow-upload floods); added a worker `"ready"` handshake so the parse clock starts only after a spawned worker reports ready; tracked parse-only elapsed time (`parse_elapsed_out`) across multi-file claims so queue waits never consume later files' parse budget; fixed the Windows 100-claim unit test and added multi-file busy-pool tests (`201` or `503`, never `400`)
- **We decided:** keep `DEFAULT_MAX_WAITING = 16` after verifying against real QA Postgres (`-k hundred` and slow-upload flood)
- **Mistakes and how they were caught:** `DEFAULT_MAX_WAITING = 64` failed the 100-thread `TestClient` test on Windows and did not protect `POST /claimants` on uvicorn; multi-file claims used a single wall-clock deadline across queue waits and parses. Caught in `docs/reviews/2026-12-26-pr39-third.md`

## 2026-12-26 · Abhinav · PR #33 second-review fixes (`feat/task-10-extract-coverage`)
- **Tool:** Gemini (Antigravity)
- **AI did:** merged `origin/main` (`ce80231`, then `91becd7` to clear an `AI_USAGE.md` merge conflict blocking CI) keeping every `AI_USAGE.md` and journal entry and matching `docs/journal/2026-12-25-abhinav.md` to `origin/main`; updated `validate_facts` to reuse `fact_problems` from `app/workflow/decide.py`; unescaped HTML entities in cited filenames via `html.unescape` in `extract.py` and `coverage.py`; checked policy-number mismatches even when `description` is `None`; logged caught errors by error type only (no document text or keys); strengthened tests in `test_validate.py`, `test_extract.py`, `test_coverage.py`, and `test_llm.py`
- **We decided:** reuse `fact_problems` from `app/workflow/decide.py` without editing `decide.py`, store unescaped filenames on returned citations, and assert the full Gemini URL so missing `"models/"` stripping fails immediately
- **Mistakes and how they were caught:** `validate.py` compared vehicle numbers verbatim (undoing the `decide.py` fix), HTML-escaped citation filenames failed verification, missing descriptions skipped the policy-mismatch check, caught errors were unlogged, and three tests passed even with their fixes removed; caught in Likhit's second review (`docs/reviews/2026-12-26-pr33-second.md`). PR #33 later conflicted in `AI_USAGE.md` after PR #52 merged; caught via `gh pr view` showing no CI checks on `377e255`

## 2026-12-26 · Abhinav · DB & search hardening (`fix/db-and-search-hardening`)
- **Tool:** Gemini (Antigravity)
- **AI did:** branched off `origin/main` (`cf213ec`); set `hide_parameters=True` in `app/db/session.py` so PII never leaks into SQLAlchemy error logs; added `_sanitize_fts_query` in `app/retrieval/search.py` to strip NUL/lone surrogates, drop >128-byte tokens, and cap full-text queries at `MAX_FTS_QUERY_CHARS = 2_000` (defect D9); added unit tests in `tests/test_search.py`
- **We decided:** keep this small hardening PR separate from `app/api/main.py` so it has zero conflicts with open PRs #39, #44, #33, and Task 13
- **Mistakes and how they were caught:** a single >2,046-byte word can still overflow Postgres `tsquery` even under a character cap; guarded with `MAX_FTS_TERM_BYTES = 128`

## 2026-12-26 - feat/embed-on-upload (Abhinav)
- **Tool:** Gemini
- **Scope:** Wired chunk embedding into `_parse_and_store_pdf` in `app/api/main.py` via a `get_embedder` FastAPI dependency (`GeminiEmbedder` when `GEMINI_API_KEY` and `GEMINI_EMBEDDING_MODEL` are set, `None` otherwise) with `502` + DB rollback on embedding failures, plus offline unit tests in `tests/test_embed_on_upload.py`.
- **Verification:** `uv run pytest` and `uvx pre-commit run --all-files` passed.

## 2026-12-26 · Abhinav · PR #44 review fixes (`feat/embed-on-upload`)
- **Tool:** Gemini (Antigravity)
- **AI did:** merged `origin/main` (`ce80231`) keeping every `AI_USAGE.md` entry; replaced raw exception text in `502` replies with a fixed message logging only error type and HTTP status code; split upload handling so all PDFs are parsed and embedded before the first DB write (and bad later files do not spend embedding calls on earlier ones); added a FastAPI lifespan startup warning when `GEMINI_API_KEY` or `GEMINI_EMBEDDING_MODEL` is missing; expanded `tests/test_embed_on_upload.py` and updated parse-failure assertions in `tests/test_api_hardening.py`
- **We decided:** never include upstream error text, URLs, or keys in `502` replies or logs; parse all files before embedding and embed all files before DB writes; leave PR #39 test-stub updates until after PR #39 merges into `main`
- **Mistakes and how they were caught:** raw embedding exceptions in the `502` body could leak the service URL, model name, or a malformed API key, and DB connections were held during embedding calls; caught in Likhit's review (`docs/reviews/2026-12-26-pr44-embed-on-upload.md`)

## 2026-12-26 · Abhinav · PR #44 second-review fixes (`feat/embed-on-upload`)
- **Tool:** Gemini (Antigravity)
- **AI did:** merged `origin/main` (`91becd7`) keeping every `AI_USAGE.md` entry; added DB precondition checks (duplicate ID and missing holder/policy/claimant) after parsing and before embedding followed by `db.rollback()` so no read transaction stays open during embedding; treated `GEMINI_EMBEDDING_MODEL="models/"` as unconfigured; updated fake sessions in `tests/test_api.py`, `tests/test_api_hardening.py`, and `tests/test_embed_on_upload.py` and added duplicate/missing-parent tests verifying zero embedding calls
- **We decided:** keep the existing `IntegrityError` -> `409` fallback for concurrent racing uploads alongside the pre-embedding checks, and follow the new merge order (PR #44 before PR #39)
- **Mistakes and how they were caught:** moving embedding before DB writes caused duplicate uploads and missing foreign keys to spend embedding calls before returning `409`, and `GEMINI_EMBEDDING_MODEL="models/"` slipped past startup checks; caught in Likhit's second review (`docs/reviews/2026-12-26-pr44-second.md`)

## 2026-12-26 · Abhinav · Stage 2 run routes (`feat/task-13-run-routes`)
- **Tool:** Gemini (Antigravity)
- **AI did:** branched off `origin/main` (`cf213ec`) after PR #51 merged `app/workflow/pipeline.py`; added `app/api/runs.py` (`POST /claims/{claim_id}/runs` returning `202` and `GET /runs/{run_id}` matching `SPEC.md` §8), mounted the router in `app/api/main.py` with two lines, and wrote offline tests in `tests/test_runs_api.py` covering auth, `503` when steps are unwired, `400`/`404`/`409`, fresh background DB session isolation, `approve` -> `completed`, step failure -> `awaiting_review`, and factory crash -> `failed` with error-type-only logging
- **We decided:** keep the router in its own module (`app/api/runs.py`) to minimize merge conflicts with open PRs #39/#44, always execute through `pipeline.run_claim()` so LangSmith tracing stays off, return `503` before creating a `Run` row when `get_step_factory()` is unwired, and open a fresh DB session inside `_execute_run` (never sharing the request session)
- **Mistakes and how they were caught:** none so far; real Postgres/LangGraph wiring waits for PR #33 to merge into `main`

## 2026-12-26 · Likhit · Libraries for Stages 3 to 5
- **Tool:** Claude Code
- **AI did:** added `neo4j`, `langgraph-checkpoint-postgres` and `streamlit`, listed their licences and switched off Streamlit's usage statistics
- **We decided:** to add all three
- **Mistakes and how they were caught:** none found

## 2026-12-26 · Likhit · Connecting the steps and the first real run
- **Tool:** Claude Code
- **AI did:** connected extract, validate and coverage to the run routes, changed the model to `gemini-3.5-flash-lite`, and ran test claims 2001, 2005, 2007 and 2010 with real Gemini on synthetic data (4 of 4 as expected)
- **We decided:** to use a model with a larger free daily limit, and to let the key be used through `--env-file .env` without being shown
- **Mistakes and how they were caught:** Claude Code had said Gemini was never used successfully; AI Studio's usage panel showed earlier requests

## 2026-12-26 · Likhit · Scoring script and first report
- **Tool:** Claude Code (overnight, unattended)
- **AI did:** wrote `evaluation/run.py` and `scoring.py` and ran the 10 test claims with `gemini-3.5-flash-lite`: 10 of 10
- **We decided:** to keep reports in `evaluation/reports/`
- **Mistakes and how they were caught:** none found

## 2026-12-26 · Likhit · Stages 3 to 5
- **Tool:** Claude Code (overnight, unattended)
- **AI did:** the graph loader, queries and flag rules; the agent loop; pause and resume with the review, trace and graph routes; 11 linked and injected test claims; the demo screen and loader; documents
- **We decided:** 21 test claims instead of 50, and light testing with no separate AI review, to meet the deadline
- **Mistakes and how they were caught:** test descriptions so alike that the copied-description rule fired (caught by the graph tests); an upload that gave up on one dropped connection (caught by the first full scoring run)

## 2026-12-27 · Likhit · Checking the overnight work
- **Tool:** Claude Code, with four read-only review agents
- **AI did:** found and fixed a hang on the first run against a new database, then had agents review the unpushed work: 21 findings held up and were fixed, 3 did not
- **We decided:** to fix all of them before pushing
- **Mistakes and how they were caught:** Claude Code's own checkpoint code hung the first assessment for ever; no test started from an empty database. It left the scoring run unchecked for nine hours and found the hang only when asked for progress. The review also showed the copied-description check missed long stories, and that some sentences in the documents were wrong

## 2026-12-27 · Likhit · Partner guide
- **Tool:** Claude Code, with two agents checking the guide and two trying to refute them
- **AI did:** rewrote `docs/PARTNER_GUIDE.md` for the finished project, then followed it on a fresh copy with empty databases
- **We decided:** the guide says plainly that `ui/`, which the plan gave to the partner, was built on Likhit's side
- **Mistakes and how they were caught:** the first draft did not say to change the old model name in an existing `.env` (caught by the checking agents). Following it showed that the screen needs `Enter` after the claim number, and that the free embedding limit can run out in a day of testing

## 2026-12-28 · Likhit · Fourth review of pull request 39
- **Tool:** Claude Code, with two review agents and two trying to refute them
- **AI did:** read and ran the partner's last push, removed each fix to see whether a test noticed, load-tested a real server and ran the attack tests
- **We decided:** nothing yet; approving is Likhit's decision; Likhit then asked for the points to be posted as a comment on the pull request
- **Mistakes and how they were caught:** one reviewer called the 100-claim refusals a merge blocker; the second agent and the project's own attack test showed it is not. No time limit was set on the agents, so the review took over an hour, found out only when Likhit asked

## 2026-12-29 · Abhinav · PR #39 fourth-review merge and tests (`fix/pdf-parse-timeout`)
- **Tool:** Gemini (Antigravity)
- **AI did:** merged `main` (`723a80e`) into `fix/pdf-parse-timeout` keeping every entry in `AI_USAGE.md` and `docs/journal/2026-12-26-abhinav.md`; combined PR #39's timeout/parse-only budget pool with `main`'s pre-embedding DB check and embedding pipeline in `app/api/main.py` (removing the duplicate `return` in `_parse_pdf_upload`, the duplicate parse loop in `create_claim`, and keeping `filename=filename`); accepted `main`'s two-rollback assertions in `tests/test_api_hardening.py`; updated `_stub_pdf_parsing` in `tests/test_embed_on_upload.py` to stub `parse_pdf_bytes_with_timeout`; added `get()` to `_TrackingDB`, replaced the busy-pool test with a real 1-worker 0.7 s-wait two-file claim test (`201`), added a real late-starting parser test (1.5 s delay with 1.0 s parse limit), and renamed the concurrency test in `tests/test_pdf_timeout.py`
- **We decided:** follow `docs/reviews/2026-12-28-pr39-fourth.md` strictly, keeping the 20-at-once / 100-burst behavior and leaving the out-of-date adversarial test and post-commit session-close issue for their own PRs
- **Mistakes and how they were caught:** Git's auto-merge left a stray `return total_pages, parsed` in `_parse_pdf_upload`, a duplicate parse loop in `create_claim`, and stale `PdfReader`/`parse_pdf_bytes` stubs in `tests/test_embed_on_upload.py` outside conflict markers; caught by Likhit's fourth review and verified by inspecting the merged code

## 2026-12-29 · Likhit · Fifth review of pull request 39
- **Tool:** Claude Code, with one review agent and one trying to refute it
- **AI did:** on an hourly watch, reviewed the partner's merge of `main`, ran the tests, the attack tests and two real servers, and posted the next fix as a comment
- **We decided:** Likhit had said to merge a change with no must-fix problem and otherwise post the fixes; this one was not merged
- **Mistakes and how they were caught:** the late-starting parser test that the fourth review asked for did not say where its helper should live, so it fails on Windows. Running the suite here caught it; GitHub's checks on Linux did not

## 2026-12-29 · Abhinav · PR #39 fifth-review fix (`fix/pdf-parse-timeout`)
- **Tool:** Gemini (Antigravity)
- **AI did:** merged `origin/main` (`481836d`) keeping every `AI_USAGE.md` entry; moved `_delayed_pool_worker_main` and `_fake_parent_spawning_child` from `tests/test_pdf_timeout.py` into `tests/spawn_helpers.py` (importing only stdlib and `app.retrieval.pdf`) so spawned Windows child processes avoid importing the full test module
- **We decided:** follow `docs/reviews/2026-12-29-pr39-fifth.md` with no app code changes
- **Mistakes and how they were caught:** keeping spawn target functions inside `tests/test_pdf_timeout.py` forced Windows child processes to import FastAPI, ReportLab, and the whole test file (~10 s, tripping the 10 s start-up timeout); caught by Likhit's fifth review on Windows

## 2026-12-29 · Likhit · Merging pull request 39
- **Tool:** Claude Code, on the hourly watch
- **AI did:** checked the partner's test fix, ran the suite on Windows, merged the pull request under Likhit's standing instruction, sent bursts of claims to the merged code and updated the documents
- **We decided:** no review agents for a change that only moved test code
- **Mistakes and how they were caught:** the plan was to list database `500`s under load as a known limit, from numbers measured before `main` was merged in. A burst on the merged code did not show them, so they were left out

## 2026-12-29 · Likhit · Updating the connection-lost attack test
- **Tool:** Claude Code, with one agent trying to fool the new test
- **AI did:** rewrote the test so the database is cut during the write, and broke the upload on purpose three ways to show the test fails
- **We decided:** change the test, not the app: the app now reads files without holding the database, which is what we asked for
- **Mistakes and how they were caught:** the old test relied on timing, so a correct change to the app made it fail. The attack tests comparison in the pull request reviews showed it. The first rewrite used a one-page file, so saving after each chunk would have passed it; the second agent showed this

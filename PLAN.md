# ClaimGraph build plan (two people)

Each stage has a gate. Don't start the next one until it is merged and approved.

## Ownership
| Person | Git name | Owns |
|---|---|---|
| Likhit | Likhit Sagar Gajja | `app/graph/`, `app/harness/`, decision rules and explain node, `data/` |
| Partner | abhinav667u | `app/api/`, `app/retrieval/`, `app/db/`, extraction, validate and coverage nodes, `ui/` |
| Both | | `app/schemas/`, `evaluation/`, `tests/`, docs |

The partner works without Claude Code. Stage 0 is Likhit's. Stage 1 is done together. In later stages, each item goes to the owner above.

## Stage 0: Git and project setup
1. Check OS, `git`, `gh`, Python 3.11+, Docker and Compose. Report what is missing and ask before installing.
2. Ask me: GitHub username (expected `Likhit37`), commit name, commit email (suggest my GitHub noreply address), repo name, public or private.
3. Ask me to run `gh auth login` myself, then check with `gh auth status`. Stop if the account is not mine.
4. `git init -b main`, then set `user.name` and `user.email` for this repo only.
5. Before the first commit, add `.gitignore` (`.env`, virtualenv, caches, data volumes, `.claude/settings.local.json`) and `.env.example`.
6. Add `README.md`, `AI_USAGE.md` (if missing), `docs/STATUS.md` (if missing), `docs/journal/`, `docs/decisions/`. Include the existing `CONCEPTS.md`.
7. Add a pre-commit hook with `gitleaks` and `ruff`.
8. Commit, show me `git log --format=full`, and ask before `gh repo create`, the first push and inviting my partner.
9. Protect `main`: the partner's pull requests need Likhit's approval; Likhit can merge without one. If the plan or repo type doesn't allow it, tell me.
10. Partner (by hand, see `docs/PARTNER_GUIDE.md`): accept the invite, run `gh auth login`, clone, set their own `user.name` and `user.email`, install the hook.

**Done when:** the commit on GitHub shows my account, a test with a fake secret is blocked, and Likhit has reviewed, approved and merged one of the partner's pull requests.

## Stage 1: Foundation and ingestion
Ask first: package manager, LLM and embedding provider, spend limit for each person. (Decided on 2026-12-24: see `docs/decisions/`.)
- First agree the Pydantic models: `ClaimFacts`, `CoverageResult`, `FraudReport`, `Decision`, `ClaimState`
- Docker Compose with Postgres (pgvector) and Neo4j
- Schema and migrations, with the vector size set to match the embedding model
- A small generator for sample claimants, policies, claims and PDFs
- FastAPI app, bearer auth, `POST /claimants`, `POST /policies`, `POST /claims`
- PDF parsing and page-aware chunks
- GitHub Actions for lint and tests

**Done when:** a sample policy and claim are stored, and CI is green.

## Stage 2: The basic pipeline
- Embeddings and hybrid retrieval
- LangGraph workflow: extract, validate, coverage, decide, explain
- `investigate` is a placeholder that returns no flags
- Decision rules as pure functions, with a unit test per rule
- `POST /claims/{id}/runs` and `GET /runs/{run_id}`
- First 10 eval cases and `evaluation/run.py`

**Done when:** covered and expired cases run end to end, and the first report is committed.

## Stage 3: Graph and agent harness
- Load claims into Neo4j
- Extend the generator with fraud rings and innocent lookalikes
- Fixed Cypher tools and a hand-written agent loop with limits, retries and tracing
- `GET /claims/{id}/graph`
- Tests with a fake LLM for step limit, bad arguments and tool failure

**Done when:** suspicious cases are flagged and lookalikes are not, with counts reported.

## Stage 4: Human review and full evaluation
- LangGraph interrupt with a Postgres checkpointer
- Review and trace routes
- All 50 cases, including injected text, with some held out; each writes cases for the other's part
- Report compares against the previous run; ask before spending on full runs

**Done when:** a paused run resumes after a restart.

## Stage 5: Demo and release
- Streamlit UI, architecture diagram, README with setup, real results and known limits
- Check `CONCEPTS.md` against the final code
- Test setup from a fresh clone
- Tag `v1.0.0` after both approve

**Done when:** a fresh clone runs with `docker compose up` and the documented steps.

## Final check
Each person explains their own part, then the other's, including one failure we hit.

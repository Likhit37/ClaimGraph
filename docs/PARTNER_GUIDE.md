# Partner guide

Everything you need to catch up and start working, assuming you have seen nothing so far. You do not need Claude Code. Use any editor, and any AI chat for help.

Updated 25 December 2026. For the latest state, read `docs/STATUS.md`.

## 1. What we are building
ClaimGraph is an assistant for motor insurance claims. It reads a claim and its policy, checks whether the damage is covered, looks for suspicious links between claims, and suggests **approve**, **reject** or **ask a human**. It never pays anyone. All data is made up.

Read in this order: `CONCEPTS.md` (plain-language ideas), `SPEC.md` (what to build), `PLAN.md` (stages and who owns what), `docs/decisions/` (choices made, with reasons).

## 2. Where we are
**Stage 0, project setup: done.**
- A check runs before every commit: `gitleaks` blocks secrets and `ruff` checks Python.
- GitHub runs tests, lint and a secret scan on every pull request.
- `main` is protected.

**Stage 1, foundation: done on 26 December.**

| Item in `PLAN.md` | State |
|---|---|
| Data models and `ClaimState` | Done, in `app/schemas/`. Waiting for your comments |
| Docker Compose with Postgres and Neo4j | Done |
| Sample-data generator | Done, in `data/` |
| Shared libraries | Done (your pull request 16) |
| Database tables | Done (your pull request 2) |
| Database migration | Done (your pull request 24) |
| API with bearer token and `POST` routes | Done (your pull request 32) |
| PDF parsing and page-aware chunks | Done (your pull request 3). Follow-ups done (pull request 25) |
| GitHub Actions for lint and tests | Done, in `.github/workflows/ci.yml` |

Checked on `main`: all the sample data goes in through the API and the GitHub checks pass. Nothing assesses a claim yet.

**Stage 2:** the decision rules were written early, in `app/workflow/decide.py`.

## 3. What has been decided
Likhit decided these. Please read them and say if you disagree.

| Choice | Meaning for you |
|---|---|
| `pypdf` to read PDFs | Do not use PyMuPDF: its licence (AGPL) puts conditions on the project |
| `uv` for libraries | Add one with `uv add`. No `requirements.txt` |
| Gemini, free tier | Model names come from `.env`. Google uses free-tier content to improve its products, so send made-up data only |
| Embeddings with 768 numbers | Ask Gemini for 768, or you get 3072 |
| SQLAlchemy with Alembic | Change the database only through migrations |
| No paid services | Do not add billing to your Gemini key |

## 4. How we work now
- You change `main` only through a pull request, and it needs Likhit's approval.
- Likhit's pull requests are merged without your approval, often by Claude Code. So `main` moves quickly: pull before you start.
- Changes to `app/schemas/`, migrations, libraries or `docker-compose.yml` go in their own small pull request. Agree shared changes first.

## 5. What is in the repository
| Path | What it holds |
|---|---|
| `app/schemas/` | The data models every step uses |
| `app/db/` | The database tables and the connection to them |
| `app/retrieval/` | Reading PDFs into page-numbered chunks |
| `migrations/` | The steps that create the database tables |
| `app/workflow/decide.py` | The rules that give approve, reject or review |
| `.github/workflows/ci.yml`, `.gitleaks.toml` | The GitHub checks and our extra secret rule |
| `data/generator.py`, `data/samples/` | Made-up claims, policies, PDFs and correct answers |
| `tests/` | Tests for the models and the generator |
| `docker-compose.yml` | The two local databases |
| `.env.example` | The settings you need, without real values |
| `pyproject.toml`, `uv.lock` | Libraries and their exact versions |
| `docs/journal/` | What was done each day |
| `docs/reviews/` | Review feedback on your pull requests |
| `AI_USAGE.md` | How AI was used |

## 6. Set up, once
1. Install Git, GitHub CLI, `uv` and Docker Desktop. On Windows:
   ```
   winget install --id Git.Git -e
   winget install --id GitHub.cli -e
   winget install --id astral-sh.uv -e
   winget install --id Docker.DockerDesktop -e
   ```
   Open a new terminal afterwards. Start Docker Desktop and accept its terms if you agree. `uv` installs Python for you if it is missing.
2. Run `gh auth login`. You already have a copy of the repository: in that folder run `git switch main` and `git pull`. (A fresh copy: `gh repo clone Likhit37/ClaimGraph`.)
3. Set your identity for this repository. Use your GitHub noreply address (GitHub → Settings → Emails), because the repository is public:
   ```
   git config user.name "your name"
   git config user.email "your-noreply-address"
   ```
4. Install the libraries and the commit check:
   ```
   uv sync
   uv tool install pre-commit
   pre-commit install
   ```
   If `pre-commit` is not found, run `uv tool update-shell` and open a new terminal.
5. Make your settings file with `cp .env.example .env`, then edit it:
   - Replace both database passwords. Use letters only, at least 8.
   - Put the same Postgres password inside `DATABASE_URL`.
   - `GEMINI_API_KEY` can stay empty for now. When needed, get your own at <https://aistudio.google.com/apikey>.

The code does not read `.env` by itself. When your code needs the settings, run it as `uv run --env-file .env ...`.

## 7. Check that it works
```
docker compose up -d --wait
uv run --env-file .env alembic upgrade head
uv run pytest
uv run python -m data.generator
pre-commit run --all-files
docker compose stop
```
You should see both databases become healthy, all tests pass (65 on 25 December) and both checks say `Passed`. The generator rewrites the same files, so `git status` should stay clean.

Database passwords are fixed when the databases are first created. Editing `.env` later does not change them.

## 8. The data models
| Model | Holds |
|---|---|
| `ClaimFacts` | What the documents say, each value with its file and page |
| `CoverageResult` | `covered`, `excluded` or `unclear`, with the clauses that say so |
| `FraudReport` | Warning flags, each with evidence |
| `Decision` | `approve`, `reject` or `review`, amount payable, reasons |
| `ReviewOutcome` | The human reviewer's answer |
| `ClaimState` | The case folder passed from step to step |

Two rules to know:
- Each fact in `ClaimFacts` is a **list**. Empty means missing. Two different values mean the documents disagree. (`description` is a single value.)
- `covered` and `excluded` must cite a clause, or the model refuses them.

`data/samples/expected.json` shows filled-in examples.

## 9. The sample data
Five claims, one per case: covered, excluded, expired policy, missing amount and conflicting amounts. Each has a three-page policy PDF and a claim form, and all but the missing-amount one have a repair estimate. Use them to test your PDF parsing and `POST` routes.

The 10 test claims are in `evaluation/cases/`, in the same layout. Do not tune anything against the ones marked `held_out` in `expected.json`.

## 10. Your pull requests and what to do next
Since 25 December, review feedback is in `docs/reviews/` instead of comments on GitHub.

| Pull request | State |
|---|---|
| [1](https://github.com/Likhit37/ClaimGraph/pull/1), setup check | Merged |
| [16](https://github.com/Likhit37/ClaimGraph/pull/16), libraries | Merged |
| [2](https://github.com/Likhit37/ClaimGraph/pull/2), database | Merged |
| [3](https://github.com/Likhit37/ClaimGraph/pull/3), PDF parsing | Merged, with follow-ups |
| [24](https://github.com/Likhit37/ClaimGraph/pull/24), migration | Merged |
| [25](https://github.com/Likhit37/ClaimGraph/pull/25), PDF fixes | Merged |
| [28](https://github.com/Likhit37/ClaimGraph/pull/28), API libraries | Merged |
| [4](https://github.com/Likhit37/ClaimGraph/pull/4), search | Next to merge. Needs `main` merged in and the journal fixed |
| [32](https://github.com/Likhit37/ClaimGraph/pull/32), API | Merged |
| [33](https://github.com/Likhit37/ClaimGraph/pull/33), workflow steps | Draft. Changes to make: `docs/reviews/2026-12-26-pr33-nodes.md` |

**In this order:**
1. `git switch main`, `git pull`, `uv sync`.
2. Pull request 4: merge `main` into it. `AI_USAGE.md` conflicts; keep both entries. In `docs/journal/2026-12-25-abhinav.md`, add your new notes below the old ones instead of replacing them. Then mark it ready.
3. Pull request 33: the changes in `docs/reviews/2026-12-26-pr33-nodes.md`.
4. The "Next pull request" list in `docs/reviews/2026-12-26-pr32-api.md`, with the small items in `docs/reviews/2026-12-25-pr24-pr25.md`.

## 11. To agree with Likhit
- The choices in section 3 and the models in section 8.

Agreed on 26 December: Likhit joins the workflow steps into one pipeline, after pull requests 4 and 33, so do not build that part. The run routes (`POST /claims/{id}/runs`, `GET /runs/{run_id}`) are yours. See `docs/decisions/2026-12-26-pipeline-owner-and-test-claims.md`.

## 12. Every task
1. Start from the latest code: `git switch main`, then `git pull`, then `uv sync`.
2. Make a branch: `git switch -c yourname/stage-topic`.
3. Do one small task from your column in `PLAN.md`.
4. Run `uv run pytest` and `pre-commit run --all-files`.
5. Update your part of `docs/STATUS.md`, add `docs/journal/YYYY-MM-DD-yourname.md`, and add an `AI_USAGE.md` entry if AI helped.
6. Check `git status` and `git diff`. Stage files by name with `git add`.
7. `git commit -m "feat(scope): summary"`
8. `git push -u origin yourname/stage-topic`, then `gh pr create`. Say what changed, why, how to run it and what to check.
9. Likhit reviews and merges your pull request.

## Rules
- Work in your own folders.
- Never push to `main`, force-push or skip the commit check.
- Never commit `.env` or keys, or paste them into an AI chat.
- Use made-up data only.
- Do not delete Docker volumes without meaning to: that erases the database.
- Do not commit code you cannot explain.

## Asking an AI for help
Paste the relevant part of `SPEC.md`, `app/schemas/models.py` and your code, then:

> I'm building this part of ClaimGraph. Explain the approach first, then help me write it in small steps with tests. Don't change the data models or add dependencies without telling me why.

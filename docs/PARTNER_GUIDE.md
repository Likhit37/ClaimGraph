# Partner guide

Where the project stands, what is left for you, and how to run it. You do not need Claude Code. Use any editor, and any AI chat for help.

Updated 27 December 2026. For the latest state, read `docs/STATUS.md`.

## 1. What we built
ClaimGraph is an assistant for motor insurance claims. It reads a claim and its policy, checks whether the damage is covered, looks for suspicious links between claims, and recommends **approve**, **reject** or **review** (ask a person). It never pays anyone. All data is made up.

`CONCEPTS.md` explains the ideas in plain words, `SPEC.md` says what it does, and `docs/walkthroughs/2026-12-27-stages-3-to-5.md` follows one claim through the system.

## 2. Where we are
All five stages in `PLAN.md` are built and on `main` (pull request 57).

On 21 made-up claims with the real model, the decision was right 21 times with no wrong approvals (`evaluation/reports/2026-12-27-0802.md`). Read that with care: the claims are invented and tidy, there are only 21 of the 50 first planned, and the same project wrote both the rules and the expected answers.

**Left to do, and your part in it:**

| Task | You |
|---|---|
| Run everything from empty databases on your computer | Sections 3 and 4 |
| Explain your own part, then Likhit's | Section 6 |
| Decide about your pull request 39 | Section 7 |
| Tag `v1.0.0` | Approve it once the rows above are done |

## 3. Set up
You need Git, GitHub CLI, `uv`, Docker Desktop and a free Gemini API key from <https://aistudio.google.com/apikey>. To install the tools on Windows:

```
winget install --id Git.Git -e
winget install --id GitHub.cli -e
winget install --id astral-sh.uv -e
winget install --id Docker.DockerDesktop -e
```

Open a new terminal afterwards, start Docker Desktop, and run `gh auth login` if you have not. Then, in your copy of the repository (for a fresh one, run `gh repo clone Likhit37/ClaimGraph` and `cd ClaimGraph` first):

```
git switch main
git pull
uv sync
uv tool install pre-commit
pre-commit install
```

`uv sync` installs the new libraries (Neo4j, Streamlit and the Postgres checkpointer). If `pre-commit` is not found, run `uv tool update-shell` and open a new terminal.

Set your name and your GitHub noreply address for this repository, if you have not:

```
git config user.name "your name"
git config user.email "your-noreply-address"
```

### Your `.env`
If you have no `.env`, make one with `cp .env.example .env`. **If you already have one, do not copy over it.** Open both files, add the lines you are missing, and make the others match the table.

**Check `GEMINI_MODEL`.** An older `.env` says `gemini-3.8-flash`, which allows only 20 free requests a day. One claim takes about 9, so change it to `gemini-3.5-flash-lite`.

| Setting | What to put |
|---|---|
| `API_BEARER_TOKEN` | Any long random word of your own |
| `POSTGRES_PASSWORD`, `NEO4J_PASSWORD` | Letters only, at least 8 |
| `DATABASE_URL` | As in `.env.example`, with your Postgres password in it |
| `NEO4J_URI` | `bolt://localhost:7687` |
| `GEMINI_API_KEY` | Your own key. Do not add billing |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-2` |

Do not paste the file, or any value from it, into an AI chat.

## 4. Run it from empty databases
**If you have started this project's databases before,** they still hold old data and old passwords. Leave them alone and start a second, empty set under another name:

```
docker compose stop
docker compose -p claimgraph-fresh up -d --wait
```

**If you never have,** just run `docker compose up -d --wait`.

Then create the tables and start the API:

```
uv run --env-file .env alembic upgrade head
uv run --env-file .env uvicorn app.api.main:app
```

Leave that running. In a second terminal, load the made-up claims and start the screen:

```
uv run --env-file .env python -m data.load_demo
uv run --env-file .env streamlit run ui/streamlit_app.py
```

On empty databases the loader prints `Added 102 records`. The screen opens at `http://localhost:8501`. Type a claim number, press `Enter`, then press **Assess this claim**:

| Claim | You should see |
|---|---|
| `CLM-2001` | Approve, with the payable amount |
| `CLM-2007` | Reject: the policy had expired |
| `CLM-2005` | Reject: an exclusion, with the pages |
| `CLM-3001` | Review: a shared phone number |

**The pause test.** While `CLM-3001` waits for your decision, stop the API (`Ctrl+C`) and start it again. Then press **Record decision** in the screen. It should finish.

A claim can take from a few seconds to over a minute on the free model. The model's answers can vary, so note any claim that gives a different result and tell Likhit.

**If a claim says "Coverage could not be checked",** Gemini refused a request. Usually a free daily limit is used up. On our key the embedding limit is 1,000 requests a day, and loading the claims once uses about 175. It resets at midnight US Pacific time (1.30 pm in India in December). Wait, then assess the claim again.

When done, stop the screen and the API with `Ctrl+C`, then run `docker compose -p claimgraph-fresh stop` (or `docker compose stop`).

### Tests
```
uv run pytest
pre-commit run --all-files
```

The tests need no database or model; a few that do are skipped. To run those too, see "Test and score" in `README.md`. **Point them only at test databases:** the graph test empties its database.

## 5. What changed since your last pull request
The work on your side paused by agreement while this was built. These are the changes to files you wrote or own.

| File | Change |
|---|---|
| `app/api/runs.py` | A run now investigates links with Neo4j, waits so as to stay under the free model limit, saves a trace, and can pause in Postgres for a person. `GET /runs/{run_id}` also returns the reviewer's answer. The request closes its database session before the run starts |
| `app/api/main.py` | Adds the two new groups of routes |
| `app/api/review.py` (new) | `POST /runs/{run_id}/review`, `GET /runs/{run_id}/trace` |
| `app/api/graph.py` (new) | `GET /claims/{id}/graph` |
| `ui/` (new) | The Streamlit screen. `PLAN.md` gives `ui/` to you, but it was built on our side with Claude Code |
| `tests/test_runs_api.py` | Updated for the new step, with tests for review |

Your extraction, validate, coverage, retrieval and database code was not edited in this work.

**Why the session is closed early.** On a new database, the first run hung for ever. The web request still held a transaction open, while the run was creating the tables for paused runs, and Postgres waits for open transactions before building their indexes. Keep this in mind if you change `start_claim_run`.

**One exception to "migrations only".** The tables for paused runs are created by LangGraph itself on the first run, not by Alembic.

New choices are recorded in `docs/decisions/2026-12-26-*.md`. The ones to read: the agent loop, pause and resume, and evaluation.

## 6. What to be able to explain
**Your part:**

| Topic | Where |
|---|---|
| Reading PDFs into page-numbered chunks | `app/retrieval/pdf.py` |
| Searching a policy by meaning and by words | `app/retrieval/search.py`, `embeddings.py` |
| Extract, validate and coverage steps | `app/workflow/extract.py`, `validate.py`, `coverage.py` |
| Tables and migrations | `app/db/`, `migrations/` |
| Routes, token check and background runs | `app/api/` |
| The screen | `ui/` |

**Likhit's part, in one line each:** the rules in `app/workflow/decide.py` make the decision, not the model; the agent in `app/harness/` lets the model pick the next check but code works out the flags; `app/graph/` turns claims into a graph to find shared phones, vehicles and garages; `pipeline.py` joins the steps and pauses the ones that need a person.

For each part, be ready to name one failure we hit. The walkthrough lists some.

## 7. Your pull request 39 (PDF time limit)
It was left out of this work, so `README.md` lists it as a known limit.

- Your last push (`9087e03`, the fixes after the third review) **has not been reviewed yet**.
- `main` has moved since, and it now conflicts in `AI_USAGE.md`, `app/api/main.py`, `docs/journal/2026-12-26-abhinav.md` and `tests/test_api_hardening.py`.

Tell Likhit whether you want to finish it or close it. To finish it, merge `main` into your branch, keep every journal and log entry, and ask for a review. Before merging, read "If pull request 44 merges first" in `docs/reviews/2026-12-26-pr39-third.md`: it has merged, and Git leaves mistakes outside the conflict marks.

## 8. How we work
- You change `main` only through a pull request, and it needs Likhit's approval.
- Likhit's pull requests are merged without your approval. So pull before you start.
- Changes to `app/schemas/`, migrations, libraries or `docker-compose.yml` go in their own small pull request. Agree shared changes first.

**Every change:**
1. `git switch main`, `git pull`, `uv sync`.
2. `git switch -c yourname/stage-topic`.
3. Make one small change. Run `uv run pytest` and `pre-commit run --all-files`.
4. Update your part of `docs/STATUS.md`, add `docs/journal/YYYY-MM-DD-yourname.md`, and add an `AI_USAGE.md` entry if AI helped.
5. Check `git status` and `git diff`. Stage files by name with `git add`.
6. `git commit -m "fix(scope): summary"`, `git push -u origin yourname/stage-topic`, `gh pr create`.

**Rules:**
- Never push to `main`, force-push or skip the commit check.
- Never commit `.env` or keys, or paste them into an AI chat.
- Use made-up data only.
- Do not delete Docker volumes without meaning to: that erases the database.
- Do not commit code you cannot explain.

## Asking an AI for help
Paste the relevant part of `SPEC.md`, the walkthrough and the code, then:

> Explain how this part of ClaimGraph works, step by step, in plain words. Then ask me questions to check I can explain it myself. Don't change the data models or add dependencies without telling me why.

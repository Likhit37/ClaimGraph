# ClaimGraph

An advisory system for motor insurance claims, using **synthetic data only**. It reads the claim documents and the policy, looks for links to other claims, and recommends **approve**, **reject** or **review**, with the pages and findings behind it. It never pays anyone; a person decides the doubtful cases.

`SPEC.md` says what it does, `CONCEPTS.md` explains it for beginners, and `docs/walkthroughs/` explains how it works and why.

## How it works

```mermaid
flowchart LR
    U[Upload claim and policy] --> P[(PostgreSQL + pgvector)]
    P --> E[Extract facts - model]
    E --> V[Validate - rules]
    V --> C[Coverage - hybrid search + model]
    C --> I[Investigate - agent]
    I <--> G[(Neo4j graph)]
    I --> D[Decide - rules]
    D --> X[Explain - rules]
    X -->|review| H[Person: approve or reject]
    X -->|approve or reject| R[Result]
    H --> R
```

- **The model reads; plain code decides.** The recommendation comes from fixed rules (`app/workflow/decide.py`).
- **The agent is hand-written** (`app/harness/`): the model chooses which check to run, within limits, and code turns the results into flags.
- **A doubtful claim pauses** until a person answers, even across a restart.

## Results

On 21 made-up claims with `gemini-3.5-flash-lite`, measured on 2026-12-27 ([full report](evaluation/reports/2026-12-27-0802.md)):

| Measure | Result |
|---|---|
| Right decision | 21 of 21 |
| Wrong approvals | 0 |
| Held-out claims right | 3 of 3 |
| Payable amount right | 9 of 9 |
| Right policy clause in the top 5 | 17 of 17 |
| Fraud flags: right, wrong, missed | 5, 0, 0 |
| Seconds per claim: average, longest | 27.9, 83.7 |

Read these with care. The claims are invented and tidier than real paperwork, there are only 21, and the same project wrote both the rules and the expected answers. A full score shows that the parts work together, not that the system would be right on real claims.

## Run it

You need [uv](https://docs.astral.sh/uv/), Docker Desktop and a free [Gemini API key](https://aistudio.google.com/apikey).

```
uv sync
cp .env.example .env
```

Edit `.env`: set your own `API_BEARER_TOKEN`, the two passwords (at least 8 characters, and the Postgres one again inside `DATABASE_URL`) and `GEMINI_API_KEY`. The passwords are fixed when the databases are first created.

```
docker compose up -d --wait
uv run --env-file .env alembic upgrade head
uv run --env-file .env uvicorn app.api.main:app
```

Leave that running. In a second terminal, load 35 made-up claims (21 of them have expected answers and are scored), then start the screen:

```
uv run --env-file .env python -m data.load_demo
uv run --env-file .env streamlit run ui/streamlit_app.py
```

The screen opens at `http://localhost:8501`. Try:

| Claim | What it shows |
|---|---|
| `CLM-2001` | A covered claim: approve, with the payable amount |
| `CLM-2007` | An expired policy: reject |
| `CLM-2005` | An exclusion: reject, citing the clause |
| `CLM-3001` | A phone number shared with another claimant: review, then you decide |

`docker compose stop` stops the databases.

## API

Every route except `/health` needs `Authorization: Bearer <API_BEARER_TOKEN>`. Interactive docs are at `http://127.0.0.1:8000/docs`.

| Route | Purpose |
|---|---|
| `POST /claimants`, `/policies`, `/claims` | Store a claimant, a policy with its document, a claim with its documents |
| `POST /claims/{id}/runs` | Start an assessment |
| `GET /runs/{run_id}` | Status and decision |
| `GET /runs/{run_id}/trace` | Each step and tool call, with timings and tokens |
| `POST /runs/{run_id}/review` | A person's answer to a paused run |
| `GET /claims/{id}/graph` | What the claim is linked to |

## Test and score

Set up the commit check once for each clone:

```
uv tool install pre-commit
pre-commit install
```

Then:

```
uv run pytest
pre-commit run --all-files
uv run --env-file .env python evaluation/run.py
```

The tests use no model and no database. GitHub runs them, the lint check and a secret scan on every pull request. A few tests need a real database and are skipped unless `NEO4J_TEST_URI`, `NEO4J_TEST_PASSWORD`, `CHECKPOINT_TEST_URL` or `RUN_DB_TESTS=1` (which uses `DATABASE_URL`) is set; point them at test databases, because the graph test empties its database. `evaluation/run.py` uses the real model and writes a dated report to `evaluation/reports/`.

## Known limits

- All data is invented, and the test claims are tidier than real paperwork.
- 21 test claims, fewer than the 50 first planned.
- Documents must be PDFs containing text; scanned images are not read.
- Reading the PDFs of one claim or policy may take 15 seconds at most, and a claim holds at most 20 files. When the PDF readers are all busy, an upload is answered `503` and must be sent again.
- The graph is rebuilt before each investigation: fine for hundreds of claims, not millions.
- One shared access token and one API process; no user accounts. It is not meant to be put on the internet.
- The free model tier is slow at times: a claim can take from a few seconds to over a minute. The app also waits so as to stay under 15 model requests a minute, so a second claim straight after the first takes longer.
- The free embedding service also has a daily limit (1,000 requests on our key; loading the demo claims uses about 175). Once it is used up, claims go to review with "Coverage could not be checked".

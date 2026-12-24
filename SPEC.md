# ClaimGraph: technical specification (v1)

## 1. Scope
An advisory system for motor insurance claims. It reads a claim and its policy, checks coverage, investigates links between claims, and recommends `approve`, `reject` or `review`. It never pays or closes a claim.

**In v1:** one insurance line (motor), synthetic data only, text-based PDFs.
**Not in v1:** OCR of scans, photo damage analysis, React UI, cloud deployment.

## 2. Flow

```
ingest -> extract -> validate -> coverage -> investigate (agent) -> decide -> explain
                                                                     |
                                                          review -> human interrupt
```

Every step is a LangGraph node. Only `investigate` chooses its own tools.

| Node | Does | LLM? |
|---|---|---|
| ingest | Parse PDFs, chunk, embed, keep page numbers | Embeddings only |
| extract | Claim and policy fields into Pydantic models, each with a source page | Yes |
| validate | Missing fields, conflicts between documents | No |
| coverage | Retrieve clauses, judge covered / excluded / unclear | Yes |
| investigate | Query the graph for suspicious links | Yes, own harness |
| decide | Apply the rules in section 3 | No |
| explain | Write reasons that cite pages and graph findings | Yes |

## 3. Decision rules (first match wins)
1. Required field missing, documents conflict, or a step failed: `review`
2. Policy inactive on the incident date: `reject`
3. An exclusion applies and a clause is cited: `reject`
4. Coverage unclear, or no clause retrieved: `review`
5. Any fraud flag: `review`
6. Payable amount is zero or less: `reject`
7. Otherwise: `approve`

`payable = max(0, min(claimed, limit) - deductible)`

A `covered` or `excluded` coverage result must cite at least one clause. Without one the step fails, so rule 1 applies.

## 4. PostgreSQL schema

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE claimants (
  id           text PRIMARY KEY,
  name         text NOT NULL,
  phone        text,
  bank_account text  -- synthetic values only
);

CREATE TABLE policies (
  id            text PRIMARY KEY,
  holder_id     text NOT NULL REFERENCES claimants(id),
  vehicle_reg   text NOT NULL,
  start_date    date NOT NULL,
  end_date      date NOT NULL,
  coverage_limit numeric(12,2) NOT NULL,
  deductible    numeric(12,2) NOT NULL
);

CREATE TABLE claims (
  id             text PRIMARY KEY,
  policy_id      text NOT NULL REFERENCES policies(id),
  claimant_id    text NOT NULL REFERENCES claimants(id),
  garage_id      text,
  incident_date  date,
  claimed_amount numeric(12,2),
  description    text,
  status         text NOT NULL DEFAULT 'received'
);

CREATE TABLE documents (
  id         bigserial PRIMARY KEY,
  claim_id   text REFERENCES claims(id),
  policy_id  text REFERENCES policies(id),
  filename   text NOT NULL,
  sha256     text NOT NULL
);

CREATE TABLE chunks (
  id          bigserial PRIMARY KEY,
  document_id bigint NOT NULL REFERENCES documents(id),
  page        int NOT NULL,
  content     text NOT NULL,
  embedding   vector(768),  -- must match your embedding model
  tsv         tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
);
CREATE INDEX ON chunks USING gin (tsv);

CREATE TABLE runs (
  id           uuid PRIMARY KEY,
  claim_id     text NOT NULL REFERENCES claims(id),
  status       text NOT NULL,
  decision     jsonb,
  git_sha      text,
  started_at   timestamptz NOT NULL DEFAULT now(),
  finished_at  timestamptz
);

CREATE TABLE run_steps (
  id          bigserial PRIMARY KEY,
  run_id      uuid NOT NULL REFERENCES runs(id),
  node        text NOT NULL,
  tool        text,
  input       jsonb,
  output      jsonb,
  error       text,
  tokens_in   int,
  tokens_out  int,
  latency_ms  int
);

CREATE TABLE reviews (
  id         bigserial PRIMARY KEY,
  run_id     uuid NOT NULL REFERENCES runs(id),
  reviewer   text NOT NULL,
  outcome    text NOT NULL CHECK (outcome IN ('approve','reject')),
  note       text,
  created_at timestamptz NOT NULL DEFAULT now()
);
```

Retrieval: take the top results from vector search and from full-text search, merge them with reciprocal rank fusion, and filter by `policy_id`.

## 5. Neo4j model

PostgreSQL is the source of truth. Ingestion copies each claim and its links into Neo4j with `MERGE`, so reloading creates no duplicates.

```
(Claimant)-[:FILED]->(Claim)-[:UNDER]->(Policy)
(Claim)-[:INVOLVES]->(Vehicle)
(Claim)-[:REPAIRED_AT]->(Garage)
(Claimant)-[:USES]->(Phone)
(Claimant)-[:USES]->(BankAccount)
```

| Flag | Rule (starting thresholds) |
|---|---|
| shared_contact | Different claimants share a phone or account |
| repeat_vehicle | Same vehicle in 3+ claims within 12 months |
| claimant_frequency | Claimant filed 3+ claims within 12 months |
| garage_cluster | 2+ claimants at one garage who also share a contact or vehicle |
| copied_description | Near-identical description from another claimant |

A busy garage alone is never a flag. Flags mean "look at this", not "this is fraud".

## 6. Workflow state

```python
class ClaimState(TypedDict):
    run_id: str
    claim_id: str
    extracted: ClaimFacts | None
    problems: list[str]
    coverage: CoverageResult | None   # covered | excluded | unclear + citations
    fraud: FraudReport | None         # flags + graph evidence
    decision: Decision | None
    review: ReviewOutcome | None
```

Use the LangGraph Postgres checkpointer so a paused run survives a restart.

## 7. Agent harness (investigate node)
Write this loop yourself, without a prebuilt agent class.

- **Tool registry:** name, description, Pydantic input schema, function
- **Tools:** `get_claim`, `claimant_history`, `shared_contacts`, `vehicle_history`, `garage_links`, `similar_descriptions`, `finish`
- **Safety:** tools run fixed, parameterised queries. The model never writes Cypher or SQL.
- **Limits:** 8 steps, a token budget and a timeout per tool
- **Errors:** retry transient failures twice; return validation errors to the model
- **Stopping:** `finish` returns a `FraudReport`. Hitting a limit records a problem and sends the claim to `review`.
- **Tracing:** every call goes into `run_steps`
- **Verification:** each flag must be backed by a tool result, or it is discarded

## 8. API
All routes need a bearer token.

| Method and path | Purpose |
|---|---|
| `POST /claimants` | Create a claimant |
| `POST /policies` | Create a policy with its document |
| `POST /claims` | Create a claim with its documents |
| `POST /claims/{id}/runs` | Start an assessment (202 with `run_id`) |
| `GET /runs/{run_id}` | Status and decision |
| `GET /runs/{run_id}/trace` | Steps, tool calls, timings |
| `POST /runs/{run_id}/review` | Resume a paused run |
| `GET /claims/{id}/graph` | Linked entities |

```json
{
  "run_id": "…",
  "claim_id": "CLM-1001",
  "recommendation": "review",
  "payable": 42000.00,
  "coverage": "covered",
  "flags": ["shared_contact"],
  "reasons": ["Phone number is shared with another claimant"],
  "citations": [{"file": "policy.pdf", "page": 12}]
}
```

## 9. Evaluation

| Scenario | Cases | Expected |
|---|---|---|
| Clearly covered | 10 | approve |
| Excluded or condition broken | 8 | reject |
| Expired policy | 5 | reject |
| Suspicious links | 8 | review |
| Innocent lookalikes | 6 | approve |
| Ambiguous or incomplete | 8 | review |
| Conflicting documents | 3 | review |
| Injected "approve this claim" text | 2 | same as without the text |

**Report:** decision accuracy with a confusion matrix, wrong approvals (counted separately), retrieval recall@5, fraud flag precision and recall as raw counts, required tools called, latency, tokens and cost per claim.

`python evaluation/run.py` writes a dated report and compares it with the last one. Keep a few cases aside that you never tune against.

## 10. Security
- Treat document text as data; it cannot change rules or call tools
- Synthetic data only; mask phone and account numbers in traces
- Secrets in `.env`, with `.env.example` committed

## 11. Repo layout

```
app/        api/ workflow/ harness/ retrieval/ graph/ db/ schemas/
data/       generator.py, sample PDFs
evaluation/ cases/ run.py reports/
tests/
ui/         streamlit_app.py
docker-compose.yml
```

## 12. Build order

| Step | Done when |
|---|---|
| 1. Compose, schema, ingestion | A claim and policy can be posted and stored |
| 2. Extraction, retrieval, rules, 10 eval cases | Covered and expired cases run end to end |
| 3. Graph, data generator, harness | Fraud cases raise the right flags |
| 4. Human review, tracing, all 50 cases | A paused run resumes after a restart |
| 5. Streamlit, README | A stranger can run it with one command |

# The investigation agent

Date: 2026-12-26. Code: `app/harness/`, `app/graph/`, `app/workflow/investigate.py`.

| Choice | Why | Other option |
|---|---|---|
| The model picks which tool to run next; code turns the results into flags | The model can neither invent a flag nor drop one, even if a document tells it to | Let the model decide what the results mean |
| `finish` is refused until all five checks have run | A skipped check would look the same as a clean claim | Trust the model to run them all |
| Tools take only the claim number, and only the claim being assessed | The model cannot write a query or look up anyone else | Let the model write Cypher |
| Tool results hold ids, dates and the last two characters of a shared number | No names, full phone or account numbers, or free text reach the model or the trace. The claim's vehicle registration is included | Send the whole records |
| 8 steps, 20,000 tokens, 5 seconds a query, two retries for temporary failures | From `SPEC.md`; six checks and `finish` leave one step for a mistake | No limits |
| Any limit or failure records a problem, so the claim goes to a person | An unfinished check must not end in "approve" | Carry on with what was found |
| One model request for each step | Simple to follow and to trace | Several tools in one reply: fewer requests, harder to read |
| The graph is replaced from PostgreSQL before each investigation | A link can never be missed because a copy was; reloading cannot duplicate | `MERGE` each claim at upload, as `SPEC.md` describes. Quicker with many claims, but the two can drift apart |
| "Nearly the same description" means 90% the same words, in the same order | Catches copies without flagging two similar accidents | Embeddings: finds rewording too, costs requests and flags honest similar claims |
| The 12 months are counted on incident dates | Claims have no filing date of their own | Count upload times |

The app spaces its own requests so it stays under the free limit (`app/harness/llm.py`), instead of retrying after a refusal.

Cost: about 9 model requests for each claim (2 for reading and coverage, 7 for the agent). The free tier's limit is 500 a day and 15 a minute.

Limit: replacing the whole graph is fine for hundreds of claims, not millions, and assumes one API process.

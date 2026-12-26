# Who joins the steps together, and the first test claims

Date: 2026-12-26. Approved by Likhit.

## Who joins the workflow steps
`PLAN.md` gives each step an owner but not the code that runs them in order.

| Option | For | Against |
|---|---|---|
| Likhit (chosen) | Likhit already owns the last two steps, decide and explain | Has to wait for pull requests 4 and 33 |
| Partner | Wrote the first three steps | Already has the search, the steps and the run routes |

Likhit joins the steps in `app/workflow/` after pull requests 4 and 33 are merged. The partner builds the run routes in `app/api/`. LangGraph is a new dependency and gets its own small pull request.

## The first 10 test claims
Likhit writes them, because the data generator is Likhit's. `uv run python -m data.generator` now writes them to `evaluation/cases/`, in the same layout as `data/samples/`, with other people and claim numbers from CLM-2001.

| Kind | Claims | Right answer |
|---|---|---|
| Covered: a collision, a theft above the limit, a fire on the first day | 3 | approve |
| Below the deductible | 1 | reject |
| Excluded: no licence, worn part | 2 | reject |
| Outside the policy period: expired, not yet started | 2 | reject |
| Cause the policy does not mention | 1 | review |
| Vehicle numbers that disagree | 1 | review |

Three are marked `held_out` in `expected.json`: never tune prompts, search or value matching against them. The rule tests still check all ten.

- A cause the policy neither covers nor excludes counts as unclear.
- An empty expected coverage means coverage is not scored for that claim.

 Suspicious links and innocent lookalikes wait for the graph in Stage 3.

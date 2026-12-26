# How the decision rules behave

Date: 2026-12-24. Written by Claude Code under Likhit's overnight approval. Please check these.

`app/workflow/decide.py` follows `SPEC.md` section 3. The spec left these points open:

| Point | Choice |
|---|---|
| First and last day of a policy | Both count as active |
| Which facts are required | Incident date, policy start and end, claimed amount, limit, deductible; since 26 December also policy number, claimant name and vehicle number (`2026-12-26-identity-facts-and-vehicle-numbers.md`). Other gaps arrive through `problems` |
| Two different values of any fact | `review`, and both pages are cited |
| No investigation result | A failed step, so `review` |
| No coverage result | Rule 4, after the expiry check. An expired claim is rejected without judging coverage |
| `payable` | Given only once coverage is `covered`. Otherwise empty |

## Where the code lives
In `app/workflow/`, which has no named owner yet. The rules are yours in `PLAN.md`.

## Ahead of the plan
This is Stage 2 work, done before Stage 1 was finished. It uses only the data models, so it does not depend on the partner's open work. To undo it, revert its pull request.

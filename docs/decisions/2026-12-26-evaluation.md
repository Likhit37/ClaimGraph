# How the system is scored

Date: 2026-12-26. Code: `evaluation/`.

| Choice | Why | Other option |
|---|---|---|
| 21 test claims, not the 50 in `SPEC.md` | The deadline is 27 December, and each claim costs about 9 free-tier requests | 50 claims: better numbers, more time |
| Each run uses a new empty database | Earlier runs cannot change the answer | Reuse one |
| Claims are all uploaded before any is assessed | Links need the other claims to be there | Upload one at a time |
| Wrong approvals are counted on their own | Paying a claim that should not be paid is the worst mistake | Only accuracy |
| Three claims are marked held out | A check that the prompts were not fitted to the test claims | None |
| Requests are spaced out | The free tier allows 15 a minute | Run at full speed and fail |

The test claims are written by the same people as the rules, and are clearer than real claims. A full score shows the parts work together; it does not show how the system would do on real paperwork.

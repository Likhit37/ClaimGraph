# Which facts identify a claim, and how vehicle numbers are compared

Date: 2026-12-26. Approved by Likhit.

## The problems
Found by testing (`docs/testing/2026-12-26-report.md`):
- **M3:** the rules could say `approve` for a claim whose documents never named the policy, vehicle or claimant.
- **M8:** `XX00 AB 1234` and `XX00AB1234` counted as two different vehicles.

## Required facts
Policy number, claimant name and vehicle number are now required, like the dates and amounts. If one is missing the result is `review`. The garage and the description stay optional. A value with no letter or digit, such as a dash, counts as missing. Words such as `N/A` or `unknown` are still accepted as values: the rules do not keep a list of them, so the step that reads the documents should leave such a fact empty.

## Vehicle numbers
| Option | For | Against |
|---|---|---|
| Ignore spaces, hyphens, dashes and capitals (chosen) | Covers how the same number is usually written | Dots and other marks still count as a difference |
| Ignore everything except letters and digits | Covers more | Two unreadable values made only of punctuation would look equal |
| Exact text | Simple | Sends honest claims to a person |

Only the vehicle number is compared this way. Every other fact must match exactly. The values themselves are stored and shown as the documents wrote them.

## One check for both steps
`fact_problems` in `app/workflow/decide.py` lists what is missing or disputed. The validate step (pull request 33) has its own copy of this check, which still compares vehicle numbers exactly, so it should call this function instead.

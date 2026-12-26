# The explain step uses no model

Date: 2026-12-26. Approved by Likhit.

## The question
`SPEC.md` said the explain step uses a model. The first draft let a model reword the reasons and kept the rewording only if its numbers and words like "not" still matched.

Review and testing showed that this check is too weak (`docs/testing/2026-12-26-report.md`, D5). For example, "An exclusion applies." could become "The exclusion was waived, so the claim is payable." and be accepted. The recommendation and amount stay the same, but the reviewer reads the false sentence.

## Options
| Option | For | Against |
|---|---|---|
| No model (chosen) | The words cannot contradict the decision; no cost, delay or quota; same output every time | The wording is fixed and plain |
| Keep the model with a stricter check | Could read more naturally | A check cannot prove two sentences mean the same |
| Keep the model and show both versions | The reviewer can compare | More to read, and the false sentence is still shown |

## What it does
Plain code (`app/workflow/explain.py`) keeps the reasons the decision rules wrote, adds one line for each piece of evidence behind a flag, and one line naming the cited pages.

A model still reads the documents (extract) and judges coverage.

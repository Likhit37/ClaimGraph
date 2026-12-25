# Overnight, 24 December 2026: read this first

Written by Claude Code, working alone under your "auto approve everything until morning".

## In short
- Abhinav's new libraries pull request is merged.
- Pull requests 2, 3 and 4 are reviewed again. None is merged.
- GitHub now tests every pull request.
- A gap in the secret check is closed.
- Your decision rules are written. This is Stage 2 work, done early.
- Stage 1 is **not** finished: the database tables, the API and PDF parsing are Abhinav's, and I did not write them.

## Merged
| Pull request | What it did |
|---|---|
| [16](https://github.com/Likhit37/ClaimGraph/pull/16) | Abhinav's libraries: SQLAlchemy, Alembic, pgvector, psycopg, httpx |
| [17](https://github.com/Likhit37/ClaimGraph/pull/17) | Extra secret rule for new-format Google keys |
| [18](https://github.com/Likhit37/ClaimGraph/pull/18) | GitHub checks: tests, lint, secret scan |
| [19](https://github.com/Likhit37/ClaimGraph/pull/19) | `pypdf` to read PDFs |
| [20](https://github.com/Likhit37/ClaimGraph/pull/20) | Decision rules and their tests |

This file arrived in the pull request after 20.

## Abhinav's open pull requests
| Pull request | Result | What is needed |
|---|---|---|
| 2, database | Unchanged. Changes still requested | Remove code pasted twice, remove the default password, add Alembic |
| 3, PDF parsing | Unchanged. Cannot run on `main` | Switch to `pypdf`, stop cutting words. Tested code is in the review |
| 4, search | Updated and good: 34 tests passed, and its database test passed for the first time | Held until Stage 1 is finished, plus two small fixes |

## Choices I made that were yours to make
Please check them. Each can be undone by reverting its pull request.

1. **Approved and merged pull request 16 under your name.** It only adds the agreed libraries.
2. **`pypdf` instead of PyMuPDF**, because of the licence. [Record](../decisions/2026-12-24-pdf-library.md).
3. **Started Stage 2 early** with the decision rules. `PLAN.md` says to finish a stage first. [Choices inside the rules](../decisions/2026-12-24-decision-rules.md).
4. **Did not merge pull request 4** although it passes: Stage 1 comes first, and Abhinav said the same.

## For you to do
1. **Ask Abhinav to replace their Gemini key.** Their `AI_USAGE.md` entry in pull request 4 says a key got into a local commit and GitHub stopped the upload. No key was found on any pushed branch.
2. Send them the message below.
3. Optional: in GitHub, Settings, Branches, make the two checks required before merging. I did not change repository settings.
4. Tell them their commits show a personal email address in this public repository. The partner guide explains the private one.

```
I reviewed your PRs, please read the new comments. Start with PR 2.
First: delete the Gemini key from your AI_USAGE note in AI Studio and make a new one.
Then pull main and run: uv sync, and pre-commit install.
docs/PARTNER_GUIDE.md is up to date.
```

## What was tested
- `main`: 58 tests, `ruff` and the secret check pass, here and on GitHub.
- Pull request 4 against a temporary Postgres with pull request 2's tables. The temporary database removed itself.
- The secret rule with made-up keys.
- Suggested code for pull request 3, in a copy. Their branch is untouched.
- Not tested: anything that calls Gemini. Your `GEMINI_API_KEY` is still empty.

## Left on your PC
- Your two databases are still running. `docker compose stop` stops them.
- The old `claimgraph-test` containers and their two volumes are still there. I did not delete them.

## To understand the rules
Read `app/workflow/decide.py` from the top: it is a checklist, and the first rule that matches ends it.

**Check yourself:** a claim has an expired policy **and** no claimed amount. Is the answer `reject` or `review`, and why?

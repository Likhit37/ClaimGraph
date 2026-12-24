# Partner guide (no Claude Code needed)

Use any editor. You can ask any AI chat for help.

## Read first
`CONCEPTS.md` (ideas), `SPEC.md` (what to build), `PLAN.md` (your tasks), `docs/STATUS.md` (where we are).

## Setup, once
1. Install Git, GitHub CLI, Python 3.11+ and Docker Desktop.
2. Run `gh auth login`, then `gh repo clone Likhit37/ClaimGraph`.
3. In the folder, set `git config user.name` and `git config user.email` (your GitHub noreply address).
4. Follow the hook setup in `README.md` once Stage 0 adds it.

## Every task
1. Start from the latest code: `git switch main`, then `git pull`.
2. Make a branch: `git switch -c yourname/stage-topic`.
3. Do one small task from your column in `PLAN.md`.
4. Run the tests and lint commands in `README.md`.
5. Update your part of `docs/STATUS.md`, add `docs/journal/YYYY-MM-DD-yourname.md`, and add an `AI_USAGE.md` entry if AI helped.
6. Check `git status` and `git diff`. Stage files by name with `git add`.
7. `git commit -m "feat(scope): summary"`
8. `git push -u origin yourname/stage-topic`, then `gh pr create`.
9. Likhit reviews and merges your pull requests. Likhit's own pull requests do not need your review.

## Rules
- Work in your own folders. Agree changes to shared files first.
- Never push to `main`, force-push or skip the hook.
- Never commit `.env` or keys, or paste them into an AI chat.
- Use made-up data only.
- Don't commit code you can't explain.

## Asking an AI for help
Paste the relevant part of `SPEC.md` and your code, then:

> I'm building this part of ClaimGraph. Explain the approach first, then help me write it in small steps with tests. Don't change the data models or add dependencies without telling me why.

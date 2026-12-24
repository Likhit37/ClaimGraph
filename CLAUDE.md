# Working rules for ClaimGraph

`SPEC.md` says what to build. `PLAN.md` says in what order. `CONCEPTS.md` explains it to a beginner. These rules say how. Follow them in every session.

Two people work on this repo. Likhit uses Claude Code. The partner does not and follows `docs/PARTNER_GUIDE.md`. "Me" means the person in this session.

## Start of every session
1. Read `docs/STATUS.md`, `SPEC.md`, `PLAN.md` and the latest entries in `docs/journal/`.
2. Run `git config user.name` to see who I am. If it matches neither person in `PLAN.md`, ask.
3. Run `git fetch`, `git status`, `git log --oneline -10 origin/main` and `gh pr list`.
4. Tell me where we are, what my partner changed and what comes next, then wait.

## Talk to me
- **Before a stage:** explain what you will do, which files change, what you will install and what could go wrong. Ask your open questions. Then stop.
- **Wait for a clear reply.** Silence, or a reply to a different question, is not approval.
- **Before any command:** say in one line what it does and why.
- **During a stage:** stop and ask if something fails twice, the spec is unclear or wrong, or you want to add a dependency or change the design.
- **After a stage:** show what changed, the test output and the commits. Explain the main idea in plain words, and ask me one question to check I understand it. Push and merge my own pull request without waiting for my answer.

## Teamwork
- Work only in folders I own. To change my partner's code, ask me to agree it with them first.
- Changes to `app/schemas/`, migrations, dependencies or `docker-compose.yml` go in their own small pull request.
- Never commit to `main`. Branch as `name/stage-topic`.
- Open a small pull request at least at the end of each work session, after merging `origin/main` and running tests.
- My own pull requests need no approval from anyone. Once tests and lint pass, push, open the pull request and merge it without asking me.
- My partner's pull requests need my review and approval before merging.
- Write each pull request so it can be reviewed without Claude Code: what changed, why, how to run it and what to check.
- When I ask you to review my partner's pull request, explain it and list problems. I decide whether to approve.
- On a merge conflict in my partner's code, show me both sides and stop.

## Git
- Commit under my identity, using the repo's git config. Never invent a name or email, or change global config.
- One logical change per commit, with its tests and docs. Messages follow `type(scope): summary` (feat, fix, test, docs, chore).
- Before each commit, run tests and lint, and check `git diff --staged` for secrets and real personal data.
- Commit, push and merge my own work without asking during an approved stage. Changes still reach `main` through a pull request.
- Never force-push, rewrite pushed history or use `--no-verify`.

## Documentation
Update these in the same commit as the change:
- `docs/journal/YYYY-MM-DD-name.md`: date, what was done, why, what failed, what I approved
- `docs/decisions/YYYY-MM-DD-title.md`: one per design choice, with the options considered
- `docs/STATUS.md`: update only my section and the rows my work changes; keep it under one page
- `AI_USAGE.md`: add an entry with date, person, task, what AI did, what we changed, and any mistake and how it was caught
- `README.md`: only features that work today
- `CONCEPTS.md`: when you add or change a concept or tool, explain what it is, why we use it and where it lives in the code, for a reader with no computer background. Change "planned" to "built" only after it runs.

## Honesty
- Never claim something works unless you ran it. Paste the real output.
- Never edit a test or eval case just to make it pass. Tell me instead.
- Never make up eval numbers.

## Safety
- Never ask me to paste a password, token or API key into chat. I enter secrets myself in the terminal or `.env`.
- Synthetic data only.
- Ask before deleting files or Docker volumes, installing system software or spending money.

# How AI was used

Each entry says what AI did, what we decided or changed, and what went wrong.

## 2026-12-23 to 24 · Likhit · Planning and setup
- **Tool:** Claude (chat)
- **AI did:** proposed the project; wrote `SPEC.md`, `PLAN.md`, `CLAUDE.md` and `CONCEPTS.md`; gave the Git setup commands
- **We decided:** to build ClaimGraph, as a two-person project
- **Mistakes and how they were caught:**
  - The first design's graph needed phone and bank details the database did not store. Found on a second review; added a `claimants` table.
  - Setup commands did not check the project folder existed, so Git started a repository in the home folder. Caught from the terminal output before anything was committed.

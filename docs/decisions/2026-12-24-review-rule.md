# Who must approve a pull request

Date: 2026-12-24. Decided by: Likhit.

## Choice
The partner's pull requests need Likhit's review and approval. Likhit's pull requests can be merged without the partner's approval.

## Options considered
1. **Each reviews the other (the earlier rule):** a second person checks all code, but Likhit's work waits for the partner.
2. **Review in one direction (chosen):** Likhit's work is not held up.

## What we give up
No second person checks Likhit's code before it reaches `main`. Tests and the commit check matter more for that code.

## Update, 2026-12-24
Likhit also asked that Claude Code push and merge Likhit's pull requests without asking, once tests and lint pass. Starting a stage still needs Likhit's approval, and the partner's pull requests still need Likhit's review.

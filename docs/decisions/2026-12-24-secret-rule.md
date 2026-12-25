# Extra secret rule for Google keys

Date: 2026-12-24. Decided by Claude Code under Likhit's overnight approval.

## Problem
Google's newer AI Studio keys start with `AQ.`. With made-up keys, gitleaks 8.30.0 caught one after `GEMINI_API_KEY=` but missed it inside a sentence. A key was nearly published that way, in notes; GitHub stopped the push.

## Choice
`.gitleaks.toml` keeps all built-in rules and adds one for this shape.

## Options considered
- **Own rule (chosen):** small and local.
- **Rely on GitHub push protection:** it works only at push time, after the key is already in a commit.
- **Upgrade gitleaks:** we found no built-in rule for this shape.

## Limits
A long word starting `AQ.` would be flagged wrongly. Shorten or reword it.

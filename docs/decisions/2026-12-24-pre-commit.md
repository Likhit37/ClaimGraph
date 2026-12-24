# Use the pre-commit tool for commit checks

Date: 2026-12-24. Approved by: Likhit.

## Choice
Run `gitleaks` and `ruff check` through the `pre-commit` tool, configured in `.pre-commit-config.yaml`.

## Options considered
1. **`pre-commit` tool (chosen):** one config file in the repo, pinned versions, and it downloads the checkers itself. Each person installs one tool.
2. **Hand-written hook script:** no extra tool, but each person installs `gitleaks` and `ruff`, and their versions can drift apart.

## Limits
- The hook is active only after `pre-commit install` in that clone.
- It runs locally and can be skipped, so it does not replace review or branch protection.

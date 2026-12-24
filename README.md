# ClaimGraph

An advisory system for motor insurance claims, using synthetic data only. `SPEC.md` says what it will do, and `CONCEPTS.md` explains it for beginners.

**Status:** setup only. There is no application yet. What works today is a check that runs before each commit.

## Set up the project

Install [uv](https://docs.astral.sh/uv/), then:

```
uv sync
```

## Set up the commit check (once per clone)

With `uv`:

```
uv tool install pre-commit
pre-commit install
```

Or with `pip`:

```
python -m pip install pre-commit
python -m pre_commit install
```

On Windows, if `python` is not found, type `py` instead.

The first run downloads the checkers, so it needs internet and takes a few minutes.

After that, every `git commit`:

- runs `gitleaks`, which refuses the commit if it finds a secret
- runs `ruff` on changed Python files (there are none yet)

## Lint and test

```
pre-commit run --all-files
```

This runs `ruff` on all Python files. `gitleaks` only looks at staged changes. There are no tests yet.

# Review of pull request 39 (PDF parsing with a time limit)

2026-12-26, commit `069a320`. Reviewed with Claude Code for Likhit. No comment was posted on GitHub.

**Verdict: needs changes before merging.**

## What held up
- A 4.5 KB file that took 85 s on `main` is now cut off after 15 s.
- 90 tests pass. No child processes are left after a normal timeout.

## Fix before merging
**Ordinary uploads sent at the same time now fail with `500`.** With 100 one-page claims at once, `main` answered all 100 in about 12 s. This branch answered 75 and failed 25, in 50 s.

Why: every file starts a new Python process, and the request holds a database connection while it waits (`db.flush()` runs first). The 15 connections run out.

Suggested fix, not tried:
- Parse all the files **before** the first database statement.
- Reuse a few parser processes, or limit how many run at once and answer `503` when full.

Then run 100 claims at once again.

## Also fix
- Each upload now takes about 0.6 s instead of 0.02 s on Windows. Reusing processes fixes this too.
- The 15 s limit is per file and a claim has no limit on files. Limit the files, or give one time budget to the whole request.
- A crashed or unstartable parser is reported as `400` "Could not parse PDF", which blames the claimant's file. Return `500` or `503` with a fixed message and log the detail.

## Small
- Error messages now include library class names such as `FileNotDecryptedError`.
- If the server is killed, a parser child runs on until its file is done.
- `408` means the client was slow; use `400` or `422`.

## Order
Merge pull request 38 first, then merge `main` into this branch. Both change `app/api/main.py`: keep both sides' settings and checks, and drop the `BytesIO` import. Combined that way, 144 tests passed, 2 skipped.

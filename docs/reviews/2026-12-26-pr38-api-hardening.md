# Review of pull request 38 (API hardening)

2026-12-26, commit `a91f4cf`. Reviewed with Claude Code for Likhit. No comment was posted on GitHub.

**Verdict: merge after small fixes.**

## What held up
- All 45 sample and test-case records are still accepted, as are Hindi, Chinese, Arabic and Telugu names, amounts of 0, and a policy that starts and ends on the same day.
- 93 tests pass, 1 skipped. The real-database test passes.
- Folders in file names and huge names are fixed (M10 and M15 in `docs/testing/`).

## Fix before merging
1. **The `401` replies lost their `WWW-Authenticate: Bearer` header.** `main` sends it. Add it back to both, with a test.
2. **A broken character (`\ud800`) in a claimant's id, name or phone still gives `500`.** Refuse it with `400`, like NUL.
3. **Amounts with more than two decimals are rounded silently** (`100.005` is stored as `100.01`), and `1e-20000` gives `500`. Refuse them with `400`.
4. **Add tests** for bad input to `POST /claims`, for claim and policy rollback, and for the page and character limits. Each of these can be removed today and every test still passes.
5. **Merge `main`.** The only conflict is `AI_USAGE.md`: keep every entry.

## Soon after
- Phone and account numbers still reach the server log when a save fails. Add `hide_parameters=True` in `app/db/session.py`. The attack test for this passes only because the NUL input is now refused earlier.
- A date in 2999 and unknown claimant fields such as `phnoe` are still accepted.
- Cutting a long file name drops `.pdf`. Cut the part before it instead.

## Our side
`tests/adversarial/test_files.py` expects a file name containing `</script>` to be kept whole, but the `/` in it rightly counts as a folder. One failure there is our test, not this pull request.

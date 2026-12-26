# Review of pull request 44 (embed PDF chunks on upload)

2026-12-26, commit `881ead4`. Reviewed with Claude Code for Likhit, using a stand-in embedding service. No comment was posted on GitHub.

**Verdict: merge after two small fixes.**

## What held up
- Vectors are stored at the right size (768) and vector search finds them.
- A failed embedding stores nothing, and the same claim can be sent again.
- Bad or duplicate uploads are refused before any embedding call.
- With `main` merged in: 137 tests pass, 1 skipped, and the attack tests give the same results as `main`.

**Not tested: the real embedding service**, its rate limits or the quality of its results.

## Fix before merging
1. **The `502` reply repeats the raw error.** It shows the service address and model name, and a badly pasted key (one with a line break in it) is shown in full. Return a fixed message and log the error type and status code on the server.
2. **Merge `main`.** The only conflict is `AI_USAGE.md`: keep every entry. `main` now stops tests from reading your Gemini settings, so your two older upload tests no longer call the real service.

## Also fix, can follow
- The database connection is held while waiting for the embedding service. With 15 slow uploads, other requests wait or get `500`. Embed all files first, then write to the database. This is the same fix pull request 39 needs.
- Uploads with no key are stored without embeddings, silently. Log a warning at startup.
- A claim with a bad later file still spends embedding calls on the earlier ones.

## Order
38, then 39, then this one. After 39 is merged, three tests here fail because `app/api/main.py` no longer uses `parse_pdf_bytes`. Update the stand-ins in `tests/test_embed_on_upload.py`.

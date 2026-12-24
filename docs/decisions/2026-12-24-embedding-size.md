# Embedding size: 768 numbers

Date: 2026-12-24. Decided by: Likhit. Partner's agreement: pending.

## Choice
Store embeddings with 768 dimensions, as `SPEC.md` already shows (`vector(768)`).

## Options considered
1. **768 (chosen):** smallest of Google's recommended sizes, so less to store and compare.
2. **1536 or 3072:** more detail per passage, more storage. 3072 is the model's default.

## What this means
- Every request must ask for 768 (`output_dimensionality`), or 3072 comes back.
- `gemini-embedding-2` normalises shortened embeddings itself, according to Google's documentation.
- Changing the size or the embedding model later means a database migration and embedding every document again.

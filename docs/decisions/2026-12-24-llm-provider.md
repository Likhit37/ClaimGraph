# AI provider: Gemini free tier

Date: 2026-12-24. Decided by: Likhit. Partner's agreement: pending.

## Choice
Use the Gemini API on its free tier. Model names come from `.env`, never from the code.

Suggested values, checked against Google's documentation on 2026-12-24:
- `GEMINI_MODEL=gemini-3.8-flash`
- `GEMINI_EMBEDDING_MODEL=gemini-embedding-2`

## Options considered
1. **Gemini free tier (chosen):** no cost; needs an API key and internet.
2. **A model run locally (for example with Ollama):** no cost and nothing leaves the computer, but needs a capable machine.
3. **A paid API:** ruled out, see the no-paid-services record.

## What this means
- Google says free-tier content is used to improve its products. Send synthetic data only.
- The documentation we read gives no free-tier rate limits for these models. Check them in Google AI Studio and handle "too many requests" errors.
- Structured output (answers matching our models) is not yet tested with these models.
- Each person uses their own key, kept in `.env`.

## Changed on 2026-12-26
`GEMINI_MODEL=gemini-3.5-flash-lite`, not `gemini-3.8-flash`. The free tier allows 20 requests a day for 3.8 Flash, which one scoring run of 10 claims uses up, and 500 for 3.5 Flash Lite (read from AI Studio's rate limit page). Embeddings are unchanged (1,000 a day).

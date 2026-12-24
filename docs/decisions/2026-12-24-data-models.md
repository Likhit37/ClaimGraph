# How the data models represent facts and coverage

Date: 2026-12-24. Proposed by: Claude Code. Merged at Likhit's request. The partner has not reviewed it.

## 1. Extracted facts keep every value found
Each field in `ClaimFacts` is a list of values, each with its file and page. Empty means missing; two different values mean a conflict. `description` is the exception: free text, one value.

Options considered:
1. **A list per field (proposed):** the validate step can see conflicts.
2. **One value per field:** simpler, but a conflict between documents is lost before anyone can check it.
3. **One `ClaimFacts` per document:** also keeps conflicts, but `ClaimState.extracted` in `SPEC.md` holds only one.

## 2. "Covered" and "excluded" need a citation
`CoverageResult` refuses either answer without at least one cited clause. This is stricter than `SPEC.md`.

Why: with "excluded" and no citation, rule 3 does not match (no cited clause) and rule 4 may not either (a clause was retrieved), so the claim could be approved.

Options considered:
1. **Refuse it in the model (proposed):** the step fails and rule 1 sends the claim to review.
2. **Handle it in the decision rules:** keeps the model loose, and relies on every rule remembering the case.

## Other choices
- `ClaimState` lives in `app/schemas/`, because `app/workflow/` has no owner yet.
- Money is exact (`Decimal`, 12 digits, 2 places) and written to JSON as a number, matching the example in `SPEC.md`.
- Unknown fields are refused.

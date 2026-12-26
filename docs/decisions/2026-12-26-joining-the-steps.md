# How the workflow steps are joined

Date: 2026-12-26. Code: `app/workflow/pipeline.py`.

| Choice | Why | Other option |
|---|---|---|
| Extract, validate and coverage are passed in to `build_pipeline` | Can be built and tested before pull request 33 merges, without a model or database | Import them directly: waits for pull request 33 |
| A step that fails adds "The <step> step failed." and the claim goes to a person | `SPEC.md` rule 1 | Let the run crash |
| A failure in decide or explain is not caught | These are our own plain code; a bug there should be seen | Turn it into "review" and hide it |
| `run_claim` switches LangSmith tracing off | Tracing would send claim text to an online service | Rely on the settings being unset |
| Every decision says "Links between claims were not checked." | The investigate step checks nothing yet, so "nothing was flagged" alone would mislead | Say nothing until Stage 3 |

LangGraph does not allow a node with the same name as a part of the state, so the coverage node is called `check_coverage`.

## For the run routes
Build once with `build_pipeline(extract=..., validate=..., coverage=...)`, then call `run_claim(pipeline, claim_id=..., run_id=...)`. Do not call the graph directly: tracing would not be switched off.

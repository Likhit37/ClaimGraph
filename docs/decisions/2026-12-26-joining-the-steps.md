# How the workflow steps are joined

Date: 2026-12-26. Code: `app/workflow/pipeline.py`.

| Choice | Why | Other option |
|---|---|---|
| Extract, validate and coverage are passed in to `build_pipeline` | Can be built and tested before pull request 33 merges, without a model or database | Import them directly: waits for pull request 33 |
| A step that fails adds "The <step> step failed." and the claim goes to a person | `SPEC.md` rule 1 | Let the run crash |
| A step can add problems but never remove one | A step that returned an empty list would otherwise clear the way to an approval | Trust every step to copy the list |
| The log records the kind of error and where, not its message | The message can hold claim text | Log everything |
| A failure in decide or explain is not caught | These are our own plain code; a bug there should be seen | Turn it into "review" and hide it |
| `run_claim` switches LangSmith tracing off | Tracing would send claim text to an online service | Rely on the settings being unset |
| Every decision says "Links between claims were not checked." | The investigate step checks nothing yet, so "nothing was flagged" alone would mislead | Say nothing until Stage 3 |

LangGraph does not allow a node with the same name as a part of the state, so the coverage node is called `check_coverage`.

## For the run routes
For each run: open a new database session, call `build_pipeline(extract=..., validate=..., coverage=...)` with steps that use that session, call `run_claim(pipeline, claim_id=..., run_id=...)`, then close the session. Building takes a few milliseconds. Do not share one session between runs: after one database error, every later claim would go to a person until a restart. Do not call the graph directly: tracing would not be switched off.

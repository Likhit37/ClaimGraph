# Adding LangGraph

Date: 2026-12-26. Approved by Likhit.

`SPEC.md` says every workflow step is a LangGraph node, and that a paused run uses its Postgres checkpointer. This adds `langgraph` (MIT licence, free). The checkpointer is a separate package, added when human review is built.

## What comes with it
- **`langsmith`** can send each run, including claim text, to an online service. It is off unless switched on in the settings. We do not use it: it is an outside service and the project uses no paid ones. The tests remove its settings, as they do for Gemini.
- **`meteorjson`** looks like a misspelt copy of `orjson`, so it was checked. Trail of Bits, a security firm, reported unfixed critical holes in `orjson` on 10 December 2026 and published `meteorjson` as a patched copy, which LangChain's libraries now use ([their report](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/)). They promise fixes until 31 May 2027.
- The old `orjson` is not installed.
- **`httpx2`** and **`httpcore2`** also look like copies. They are Pydantic's maintained version of `httpx`.

## Still to do when the steps are joined
- Turn online tracing off in the app's own code, not only in tests.
- Say in a decision's reasons that links between claims were not checked, until Stage 3.

## Options
| Option | For | Against |
|---|---|---|
| LangGraph (chosen) | What `SPEC.md` names; gives pause and resume later | 25 new packages |
| Call the steps in order with plain code | No new packages | Pause and resume would have to be written by hand |

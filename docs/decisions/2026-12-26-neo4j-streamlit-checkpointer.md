# Three libraries for Stages 3 to 5

Date: 2026-12-26. Approved by Likhit. All free.

| Library | What for | Named in | Licence |
|---|---|---|---|
| `neo4j` | Send fixed queries to the graph database | `SPEC.md` 5 and 7 | Apache 2.0 |
| `langgraph-checkpoint-postgres` | Save a paused run so it survives a restart | `SPEC.md` 6 | MIT |
| `streamlit` | The demo screen | `SPEC.md` 11 | Apache 2.0 |

Streamlit sends usage statistics unless told not to. `.streamlit/config.toml` switches that off and lets only this computer open the screen. `psycopg-pool`, which comes with the checkpointer, is LGPL, like `psycopg`, which we already use.

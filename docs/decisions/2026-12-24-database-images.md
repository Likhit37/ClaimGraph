# Database images for Docker Compose

Date: 2026-12-24. Approved by: Likhit. Partner has not reviewed.

## Choice
`pgvector/pgvector:pg17` and `neo4j:2026.11-community`, reachable only from the local computer, with data kept in named volumes.

## Options considered
- **Postgres 17 (chosen) or 18:** 17 has been in use longer. Moving to 18 later means copying the data across.
- **pgvector image (chosen) or plain Postgres:** the plain image lacks the extension.
- **Neo4j Community (chosen) or Enterprise:** Enterprise is paid.
- **Named volumes (chosen) or folders in the project:** database files in Windows folders are slow and prone to permission errors.

## Notes
- The extension itself is switched on by the first migration, not by Compose.

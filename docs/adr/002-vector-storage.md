# ADR 002 — Embeddings live in SQL Server's native VECTOR column

- **Status:** Accepted
- **Date:** 2026-12-12
- **Work item:** 005

## Context

The AI assistant foundation (work item 005) needs the catalog — `Course`, `Faq`,
`ClassTimetable` — to exist as embeddings, with a similarity-search process over them, so
the assistant can retrieve semantically relevant records before answering a user.

The project runs entirely on one stack: Django 6.1 + DRF on **SQL Server 2025 Express
(LocalDB)** via mssql-django, with no Docker and no cloud datastores. The third-party
service recommender was consulted for vector stores (Qdrant, Chroma, pgvector, Pinecone,
Weaviate) and offered none: no catalog match for this stack, its own finding being that the
existing database already has verified native support.

Verified on the actual instance during spec: `VECTOR(n)` columns, JSON-array string
casts (`CAST('[1.0, 0.0]' AS VECTOR(3))`) and `VECTOR_DISTANCE('cosine', …)` all work, and
`'-5'`-style exponent JSON is accepted too. The catalog is a school's course list:
hundreds to low thousands of rows, where an exact nearest-neighbour scan is immediate —
ANN infrastructure buys nothing at this scale.

## Decision

Embeddings are stored **in the existing SQL Server database**, in one additional table
(`Embedding`, managed by the ORM's migrations), whose vector column is the native
`VECTOR(384)` type added via migration-embedded raw DDL. One row per embedded catalog
record, keyed by `(resource_type, resource_id)` — the row and its embedding live in the
same transaction boundary and no second datastore exists to keep consistent.

- **Search** runs `VECTOR_DISTANCE('cosine', e.embedding, <query-vector>)` in a
  parameterised query per resource type, ordered ascending, joined back to the resource
  tables for display fields. At this row count, exact scan is the right tool.
- **Provider choice** (`local` sentence-transformers / `http` OpenAI-compatible / `fake`
  for tests) is separate from this ADR's storage decision; see
  `catalog/embeddings/` and `EMBEDDINGS` in `config/settings.py`.
- **Embedding dimension (384)** is fixed by the local default model
  (`all-MiniLM-L6-v2`): the `VECTOR(384)` column size is literal DDL in migration 0004
  and the raw reader/writer SQL. A model change that changes the dimension means:
  new migration replacing the column (rebuild, since VECTOR columns cannot be altered
  in place), then `python manage.py refresh_embeddings --force`. Documented in
  `.env.example` (`EMBEDDING_MODEL`) and this ADR, not solved generically at runtime.

## Alternatives considered

- **Qdrant / Milvus / Weaviate** (dedicated vector DB): strong search ergonomics, but needs
  Docker or a cloud account the project explicitly avoids, introduces dual-write
  consistency between two stores, and is out of proportion for this row count. Rejected.
- **Chroma (embedded, no server):** same fundamental objection — a second storage engine
  with its own file format, query language and failure modes, no better ranking.
  Rejected.
- **Postgres + pgvector:** would mean leaving MSSQL entirely — re-hosting the whole
  project to gain a vector type the existing database already has. Rejected.
- **Embedding as a `NVARCHAR(MAX)` JSON column in MSSQL:** works on any SQL Server version,
  but scoring requires materialising vectors per row at query time — slow, and loses the
  in-engine distance function. Rejected for 2025+; the compat case would have to accept it.
- **`nvector`-style ORM custom field:** mssql-django 2.0 has no `VectorField`, and writing
  one that emits `VECTOR(n)` DDL through the schema editor buys nothing over migration-embedded
  DDL while adding a real abstraction to maintain. Vectors pass only through the
  parameterised-SQL seam in `catalog/services/embedding_sync.py` (writes) and
  `catalog/selectors/vector_search.py` (reads). Rejected as over-engineering, revisited only
  if vector CRUD ever spreads beyond one service and one selector.
- **Wait for ANN support and no vectors until then** (`HNSW`/`diskann` are SQL Server 2025
  features under active development): rejected for the same scale reason — exact scan
  handles thousands of rows instantly.

## Consequences

- **SQL Server 2025+ becomes a hard deployment requirement** for the whole API that enables
  search: `VECTOR(384)` columns and `VECTOR_DISTANCE` do not exist on older versions.
  `.env.example` calls this out at the SQL Server section header.
- **`makemigrations --check` still guards schema drift:** the Embedding model declares the
  bookkeeping fields (type, id, content hash, refreshed-at) normally, so Django tracks the
  table; only the vector column is exempt DDL, because Django has no type for it.
- **Search does not rank records without an embedding row** — rows created before the first
  `refresh_embeddings` backfill are invisible to search until it runs. The sync hooks
  (work item 005, ticket 02) make new and edited rows land automatically after the backfill;
  the command stays as the repair heal for provider outages and admin-side bulk edits.
- **Vector reads/writes never happen via the ORM**, so they are invisible to admin logs and
  raw-Django-query-call counting: the two seams above are where any vector landing must be
  audited. Verified binding detail: long Python string parameters arrive as `ntext`, which
  SQL Server refuses to cast directly to `vector`, so the insert goes
  `CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR(384))`.
- **The `search` endpoint should never surface a 500 from vector type mismatches** — a
  query vector built by the fake provider (tests) and the real provider (dev/prod) are both
  exactly 384 floats, so a dimension mismatch is a deployment error the migration and the
  `embed_texts` guard both refuse early.

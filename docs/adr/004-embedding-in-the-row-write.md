# ADR 004 — The embedding is written with the row, in one transaction

- **Status:** Accepted
- **Date:** 2026-12-14
- **Work item:** 006 (revises ADR 003)
- **Supersedes:** 003 "Each catalog row carries its own embedding" (storage decision kept,
  write path replaced)

## Context

ADR 003 stored one vector per catalog row, in a nullable `embedding VECTOR(384)` column, but
declared the column **outside** the model because `mssql-django==2.0.0` ships no vector field.
The consequences that made it the wrong shape:

1. **Django could not write the column.** `Model.save()` builds its `INSERT`/`UPDATE` from the
   fields declared on the class, so `embedding` was never in that statement. Every write was
   therefore two statements: `INSERT` the row, then `UPDATE` the vector -- a second
   round-trip per write.
2. **The vector arrived after commit** (`transaction.on_commit`), so a reader could observe a
   row without its vector, and a failed embedding left a `NULL` that only a management
   command could repair.
3. **Two models of the same table.** The migration created the column with raw SQL, the model
   did not know it, and the service module had its own `UPDATE` statements per table.

## Decision

**1. The column is a model field.** `catalog/models/vector.py` defines `VectorField(dim)`:
`db_type()` returns `vector(384)`, `get_placeholder()` binds values as
`CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384))` (pyodbc sends the JSON text as `ntext`, which
SQL Server refuses to convert), `get_prep_value()` serialises a `list[float]` to a JSON array,
`from_db_value()` decodes the bytes the driver returns. `Course`, `Faq` and `Class_Timetable`
declare `embedding = VectorField(dim=384, null=True, blank=True, editable=False)`.

**2. The vector is built before the save and travels in the same statement.**
`perform_create` and `perform_update` call `embed_row(serializer.instance)`, which only sets
`instance.embedding` in memory, and then `serializer.save()` once. Result:

| Request | Before (ADR 003) | Now |
| --- | --- | --- |
| `POST` | `INSERT` + after-commit `UPDATE` | **one `INSERT`** including `[embedding]` |
| `PATCH` of an embedded field | `UPDATE` + after-commit `UPDATE` | **one `UPDATE`** including `[embedding]` |
| `PATCH` of another field | `UPDATE` (+ no vector write) | `UPDATE` **without** `[embedding]` |

One statement means one transaction, one connection checkout, and no window in which the row
is visible without its vector. `catalog/services/embeddings.py` keeps only the text recipes,
`embed_row`/`embed_rows`, `embedded_fields_changed` and the `EmbeddingUnavailable` error; the
per-table `UPDATE`/`SELECT … IS NULL` SQL is gone.

**3. A failed embedding refuses the write: `503 Service Unavailable`.** `embed_row` wraps the
provider call, logs with `logger.exception` and raises `EmbeddingUnavailable` (a DRF
`APIException`, `detail` = "The embedding model is unavailable, so this record was not saved.
Try again shortly."). The row is not created, so the table can never contain a half-written
record, and the client can simply retry. Inside a transaction the exception rolls the write
back; `refresh_embeddings` heals rows created outside the API (admin, shell, `bulk_load`),
which still have no vector.

**4. `0006` is `AddField`, not raw DDL.** Since `0004`/`0005`/`0006` had never been applied to
any real database (the development database was at `0003`), 0006 was rewritten in place as
three `AddField`s; there is no raw-SQL migration and no "adopt the column" follow-up.

## Alternatives considered

- **Keep ADR 003's two-statement write and hide it.** Rejected: it was the actual complaint,
  and the second statement bought nothing once the column is a field.
- **Raw-SQL service** (hand-written `INSERT`/`UPDATE` per table carrying the vector). Also one
  statement, but six hand-written statements, and the admin/`bulk_create` paths would keep
  writing `NULL`. Rejected in favour of the field.
- **`TextField` over the real column** (`SeparateDatabaseAndState`). Rejected: the ORM would
  believe it may write `nvarchar` into a `VECTOR` column.
- **Embed after commit and keep rows with `NULL` on failure** (ADR 003's choice). Rejected:
  it makes "row exists" and "row is searchable" disagree, and needs a repair command for a
  case the client can simply retry.

## Consequences

- A write now takes as long as the embedding model: the model call happens before the save,
  inside the request. A model outage returns `503` and stores nothing.
- The vector is written inside the row's transaction, so a slow model holds the write lock for
  that row while inference runs. Concurrent writes therefore queue.
- `refresh_embeddings` remains for rows written outside the API; it uses `embed_rows` (one
  provider call per batch) and reports how many rows it wrote.
- `NULL` is still allowed: SQL Server cannot add a `NOT NULL` column to a populated table, and
  `bulk_load`/shell writes bypass the API.
- Changing the model dimension is still a migration: SQL Server cannot `ALTER` a
  `VECTOR(n)` to another `n`.

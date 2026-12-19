# ADR 003 — Each catalog row carries its own embedding

- **Status:** Superseded by ADR 004 (the column is now a model field, written in the row's own
  INSERT/UPDATE)
- **Date:** 2026-12-13
- **Work item:** 006
- **Supersedes:** 002 "Vector storage" (deleted with the design it described)

## Context

Work item 005 stored every vector in one side table, `Embedding`
(`resource_type`, `resource_id`, `embedding VECTOR(384)`, `content_hash`, `refreshed_at`),
kept in step by a write-through service called from every catalog write, and read it back
from `GET /api/v1/search/`.

That design had costs the catalog never repaid:

1. **Every write touched two tables** and needed a delete hook for each resource, because a
   side-table row does not die with the catalog row it describes (`resource_id` was not even
   a foreign key).
2. **`content_hash` was bookkeeping for its own sake.** It existed only to answer "does this
   row need a new vector?", a question the row itself can answer if it holds the vector.
3. **The relationship to the row was implicit.** Nothing in the schema said a course *has* a
   vector, and repairing drift meant reconciling two tables.

The requirement for this work item was stated in terms of rows: embed a course's
name + description + type, an FAQ's question + answer, and a timetable entry's
date + from + to + max students, and re-embed when one of those fields changes.

## Decision

**1. One nullable `embedding VECTOR(384)` column per catalog table.** Uniform column name
`embedding` on `Course`, `FAQ` and `Class_Timetable`. Migration `0005` drops the `Embedding`
table (005's), `0006` adds the three columns. `NULL` means "not embedded yet" and is the
only state `refresh_embeddings` looks for.

**2. The column is deliberately not a model field.** `mssql-django==2.0.0` ships no
`VectorField`, and the workarounds all lie:

- a `TextField` declared over the real `VECTOR` column (`SeparateDatabaseAndState`) makes
  the ORM believe it may write `nvarchar` into a vector column, and any future `Model.save()`
  or `bulk_create()` would do exactly that;
- a `TextField` column plus a second vector column is two columns for one concept.

So the DDL is raw in the migration, and `catalog/services/embeddings.py` is the only module
that reads or writes a vector. Consequence: `makemigrations --check` stays green, because
the model state does not mention the column at all.

**3. Text recipes live beside the writers** (`catalog/services/embeddings.py`):

| Table | Vector built from | Not included |
| --- | --- | --- |
| `Course` | `course_name`, `course_description`, `course_type` | `course_fees` |
| `FAQ` | `faq_question`, `faq_answer` | the course's name |
| `Class_Timetable` | `class_timetable_date`, `_from`, `_to`, `_max_student` | the course's name |

**4. Writes are explicit service calls scheduled with `transaction.on_commit`**, from
`perform_create` / `perform_update` — never signals. An update compares the stored row with
`serializer.validated_data` over exactly the embedded fields, so editing `course_fees`
does not re-embed. A delete needs no hook: the vector is part of the row and disappears
with it.

**5. A failed embedding never fails the request.** The callback logs with `logger.exception`
and leaves the vector `NULL`; `manage.py refresh_embeddings` heals it later. Embedding
inside the request transaction was rejected: a model outage must not make catalog CRUD
return `500`.

**6. Providers:** `local` (sentence-transformers `all-MiniLM-L6-v2`, lazy singleton, the
default) and `fake` (deterministic, forced by `config/settings_test.py`). The `http`
OpenAI-compatible provider was deleted with 005, and `requests` with it.

## Alternatives considered

- **Keep 005's side table** (`Embedding` + `content_hash` + `refreshed_at`). It is the right
  shape when one row needs several vectors (one per model, say) or when vectors are shared
  between rows. Neither holds here, and the requirement explicitly describes per-table
  columns. Rejected.
- **A `TextField` model field over the real column.** Rejected: see decision 2.
- **Embed synchronously inside the write's transaction.** Simplest to follow, but couples
  catalog availability to the embedding model and makes a model outage a `500`. Rejected.
- **Django signals (`post_save`/`post_delete`).** Rejected by the project coding standards:
  the write path must stay visible in the viewset.

## Consequences

- **Existing rows need one backfill.** The columns are added as `NULL`, and the ORM's inserts
  never mention them, so a populated database keeps `NULL` vectors until
  `python manage.py refresh_embeddings` runs. It is also the repair path after admin/shell
  bulk edits and after switching provider or model.
- **The column can never be `NOT NULL`.** SQL Server refuses to add a `NOT NULL` column to a
  populated table, and the ORM would have to be taught about the column to insert a value.
- **Changing the dimension is a schema change.** SQL Server cannot `ALTER` a `VECTOR(n)` to a
  different `n`; switching to a model with another dimension means adding a new column,
  re-backfilling, then dropping the old one in a later migration.
- **Renaming a course no longer refreshes its FAQs' or timetable entries' vectors**, because
  those recipes hold the row's own text only (accepted; it also keeps a course rename from
  becoming an N-row write).
- **No index on the vector column.** SQL Server rejects a key/statistics index on `VECTOR`
  (`INCLUDE` is allowed), so a future similarity search must scan per table; adding
  `/search/` back means re-introducing a read path over these columns.
- The write path is three small additions to the existing viewsets and one service module;
  there is no background worker and no second table to keep consistent.

# Test cases — Catalog embeddings (work item 006)

Executed at Step 7 against a throwaway database (`SchoolAIAssistant_manualtest`), never the
development database.

The requirement under test: a `Course` embeds its name + description + type, an `FAQ` embeds
its question + answer, a `Class_Timetable` row embeds its date, from, to and max students;
each lives in the row's own `embedding VECTOR(384)` column; a change to one of those fields
re-embeds, a change to any other field does not.

Setup: one `Core` course ("Mathematics") with a description, one FAQ on it, one timetable
entry. `SELECT CAST([embedding] AS NVARCHAR(MAX))` is the only way to read a vector (the
column is not a model field).

| ID | Case | Expected |
| --- | --- | --- |
| TC-001 | Schema: vector columns | `Course`, `FAQ` and `Class_Timetable` each have one `embedding` column, type `vector(384)`, nullable |
| TC-002 | Schema: side table | no `Embedding` table exists (migration `0005`) |
| TC-003 | Schema: no index on the vector | no key/statistics index on any `embedding` column |
| TC-004 | `POST /api/v1/courses/` as staff | `201`; the new row's `embedding` is a 384-float JSON array |
| TC-005 | Course vector content | contains words from name, description and type; contains no digit from `course_fees` |
| TC-006 | `PATCH /api/v1/courses/{id}/` `{"course_name": ...}` | `200`; the vector changed |
| TC-007 | `PATCH /api/v1/courses/{id}/` `{"course_fees": ...}` | `200`; the vector is byte-identical |
| TC-008 | `POST /api/v1/faqs/` as staff | `201`; the new FAQ's `embedding` is set |
| TC-009 | `PATCH /api/v1/faqs/{id}/` `{"faq_answer": ...}` | `200`; the vector changed |
| TC-010 | `POST /api/v1/timetable/` as staff | `201`; the new row's `embedding` is set |
| TC-011 | `PATCH /api/v1/timetable/{id}/` `{"class_timetable_max_student": ...}` | `200`; the vector changed |
| TC-012 | `DELETE /api/v1/courses/{id}/` as staff | `204`; the course, its FAQs and timetable rows are gone, so nothing is left holding their vectors |
| TC-013 | `GET /api/v1/search/?q=...` | `404` (the 005 endpoint is deleted) |
| TC-014 | `python manage.py refresh_embeddings` on rows created outside the API | every `NULL` vector is filled; output counts the rows written |
| TC-015 | Re-run `refresh_embeddings` with no NULL vectors | nothing written; output says so |
| TC-016 | `refresh_embeddings --type faq` | only FAQ vectors written; `Course`/`Class_Timetable` vectors untouched |
| TC-017 | `refresh_embeddings --force` | every row's vector rewritten, including rows that already had one |
| TC-018 | Provider down during `POST /api/v1/courses/` | `201`; the row exists with a `NULL` vector; one `ERROR` log naming `refresh_embeddings` |
| TC-019 | `python manage.py makemigrations --check --dry-run` | "No changes detected" (the columns are not model state) |
| TC-020 | `python manage.py migrate` on a database with existing rows | applies `0005` and `0006` without error; existing vectors are `NULL` until TC-014 runs |

Out of scope for this pass (documented deferrals): similarity search over the new columns,
re-embedding FAQs and timetable rows when their course is renamed, a non-nullable vector
column, and any background worker.

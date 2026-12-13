# Test cases — Catalog API (work item 003)

Executed at Step 7 against a throwaway database (`SchoolAIAssistant_manualtest`), never the
development database. Each case lists the request, the expected result, and the rule it
protects.

Setup: one `Core` course, one `Elective` course, one FAQ on the Core course, one timetable
entry on 2026-03-30 and one on 2026-03-31.

| ID | Case | Expected |
| --- | --- | --- |
| TC-001 | `GET /api/v1/courses/` | `200`; body has `count`, `next`, `previous`, `results`; 2 rows |
| TC-002 | `GET /api/v1/courses/?course_type=Elective` | `200`; 1 row, the Elective course |
| TC-003 | `GET /api/v1/courses/?search=Mathematics` | `200`; 1 row |
| TC-004 | `GET /api/v1/courses/{uuid}/` | `200`; `course_id` equals the requested UUID |
| TC-005 | `GET /api/v1/courses/{random-uuid}/` and `.../not-a-uuid/` | `404` for both |
| TC-006 | `POST /api/v1/courses/` unauthenticated | `403`; no row created |
| TC-007 | `POST /api/v1/courses/` as authenticated non-staff | `403`; no row created |
| TC-008 | `POST /api/v1/courses/` as staff | `201`; returned `course_id` is a UUID string |
| TC-009 | `POST /api/v1/courses/` with `course_fees=-1` as staff | `400`; error names `course_fees` |
| TC-010 | `GET /api/v1/faqs/?course={core}` | `200`; 1 row, includes `course_name` |
| TC-011 | `GET /api/v1/faqs/?course=not-a-uuid` | `400`; error names `course` |
| TC-012 | `GET /api/v1/timetable/?date_from=2026-03-01&date_to=2026-03-31` | `200`; 2 rows (both boundary days included) |
| TC-013 | `GET /api/v1/timetable/?date_from=2026-13-99` | `400`; error names `date_from` |
| TC-014 | `POST /api/v1/timetable/` with `from=11:00, to=10:00` as staff | `400` |
| TC-015 | `POST /api/v1/timetable/` duplicating course/date/start | `400` |
| TC-016 | Create timetable with `max_student=0` (ORM, bypassing serializer) | `IntegrityError` from `ck_timetable_capacity_positive` |
| TC-017 | `DELETE /api/v1/courses/{uuid}/` as staff | `204`; its FAQs and timetable rows are gone |
| TC-018 | Schema: UUID columns | `uniqueidentifier` for all `*_id` columns in `Course`, `FAQ`, `Class_Timetable` |
| TC-019 | Schema: foreign keys | both `FAQ` and `Class_Timetable` FKs report `delete_referential_action_desc = CASCADE` |
| TC-020 | Schema: indexes | `ix_course_name`, `ix_course_type`, `ix_timetable_date`, `uq_timetable_slot` exist; no duplicate timetable `course_id` index |

Out of scope for this pass (documented deferrals): token auth, throttling, OpenAPI, semantic
FAQ search. Embedding columns are covered by `docs/testcases/catalog-embeddings.md`.

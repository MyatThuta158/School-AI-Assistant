# Test cases — semantic search (work item 005)

Executed at Step 7 against a throwaway database (`SchoolAIAssistant_manualtest`), never the
development database. These cases need the **real local provider** (the default
`EMBEDDING_PROVIDER=local`), because ranking quality is the point; the automated suite uses
the deterministic fake provider instead.

Setup, in the throwaway database:

```bash
python manage.py migrate
python manage.py refresh_embeddings
```

Seed one `Core` course named "Mathematics" whose description says it covers algebra and
geometry, one `Elective` course named "Art" described as painting and drawing, one FAQ on
Mathematics asking "Refund policy?" with the answer "Two weeks.", and one timetable entry
for Mathematics on 2026-03-30 from 09:00 to 10:30 with 30 seats.

| ID | Case | Expected |
| --- | --- | --- |
| TC-V01 | `GET /api/v1/search/?q=can+I+get+my+money+back` | `200`; the refund FAQ is the first result even though the query shares no keywords with the question |
| TC-V02 | `GET /api/v1/search/?q=something+creative+for+beginners` | `200`; the Art course ranks above unrelated rows |
| TC-V03 | `GET /api/v1/search/?q=math+class+next+week` | `200`; the timetable row is present, with `date` `2026-03-30` and times `09:00`/`10:30` |
| TC-V04 | `GET /api/v1/search/?q=refund&type=faq` | `200`; every returned `resource_type` is `faq` |
| TC-V05 | `GET /api/v1/search/?q=refund&limit=1` | `200`; at most 1 result |
| TC-V06 | `GET /api/v1/search/?q=refund&limit=1000` | `200`; at most 20 results (limit is capped, not rejected) |
| TC-V07 | `GET /api/v1/search/` and `?q=` (blank) | `400`; body has a `q` field message |
| TC-V08 | `GET /api/v1/search/?q=refund&type=teacher` | `400`; body has a `type` field message |
| TC-V09 | `POST /api/v1/courses/` as staff with name "Robotics", then immediately `GET /api/v1/search/?q=robotics` | `201`, then `200`; the new course appears without re-running `refresh_embeddings` |
| TC-V10 | `DELETE /api/v1/courses/{mathematics}/` as staff, then `GET /api/v1/search/?q=refund&type=faq` | `204`, then the FAQ result is gone (its row and embedding were removed) |
| TC-V11 | `DELETE /api/v1/faqs/{refund}/`, then search the refund phrasing again | `204`, then no FAQ hit for that row |

Notes:

- Scores are cosine similarity (`1 - VECTOR_DISTANCE`), so a perfect match is `1.0`.
- Results are a bounded top-k; a nonsense query still returns the nearest rows rather
  than an empty list unless there are no embedding rows at all.
- TC-V09 depends on the write-through hooks (ticket 02); TC-V10/V11 prove there are no
  ghost vectors after deletes.
- The SQL-level checks (`VECTOR_DISTANCE(row, row) = 0` for every embedded row) are in
  `docs/adr/002-vector-storage.md` and the provider/sync tests.

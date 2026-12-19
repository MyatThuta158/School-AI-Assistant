# Test cases — FAQ hybrid search (work item 007)

> The text half now uses `CHARINDEX` predicates instead of `LIKE`
> (`catalog/selectors/text_predicates.py`); every case below still holds, and
> `catalog/tests/test_text_predicates.py` covers the predicates directly.

Executed at Step 7 against a throwaway database, never the development database.
Automated coverage for the same behaviour lives in `catalog/tests/test_faq_search.py`
(`python manage.py test catalog`), using the deterministic fake embedding provider.

The requirement under test: one public function takes a student's question, searches the FAQ
question column (using its new `ix_faq_question` index) and the existing
`embedding VECTOR(384)` column, runs both concurrently, and returns FAQ rows ranked by
Reciprocal Rank Fusion.

Seed: a throwaway course with FAQs whose questions and answers differ, and one FAQ left with a
`NULL` embedding.

| ID | Case | Expected |
| --- | --- | --- |
| TC-001 | Schema: question index | `sys.indexes` for `FAQ` contains `ix_faq_question` on `faq_question` |
| TC-002 | Schema: question type | `faq_question` is `nvarchar(1000)` (500 characters), not `nvarchar(max)` |
| TC-003 | `python manage.py migrate` on a database already at `0006` | `0007` applies without error |
| TC-004 | `python manage.py makemigrations --check --dry-run` | "No changes detected" |
| TC-005 | `POST /api/v1/faqs/` with a 501-character question as staff | `400` naming `faq_question`; no row created |
| TC-006 | `search_faqs("refund")` where a question starts with "Refund" | that FAQ is first |
| TC-007 | `search_faqs("refund")` where a question only contains "refund" mid-sentence | that FAQ is returned |
| TC-008 | `search_faqs("refund")` where "refund" appears only in an answer | that FAQ is returned by the vector ranking |
| TC-009 | Same question for an FAQ with a `NULL` embedding | the row is still returned by the text ranking |
| TC-010 | An FAQ matched by both rankings vs. one matched by only one | the both-matched FAQ ranks higher |
| TC-011 | `search_faqs("   ")` | `[]` and no SQL or provider call |
| TC-012 | Catalog with no FAQ rows | `[]` |
| TC-013 | Provider raises during embedding | text matches still returned; one `ERROR` log from `catalog.selectors.faq_search` |
| TC-014 | Both searches fail | `[]`, no exception to the caller |
| TC-015 | Run the function twice with the same question | identical ordering |
| TC-016 | `search_faqs(question, limit=2)` with 5 matches | 2 rows |
| TC-017 | Estimated plan (`SET SHOWPLAN_TEXT ON`) for `faq_question LIKE 'laptop%'` | `Index Seek (…) ix_faq_question` |
| TC-018 | Estimated plan for `faq_question LIKE '%laptop%'` | `Index Scan` over `ix_faq_question` (documented limitation) |
| TC-019 | Real MiniLM model: paraphrased question ("is attendance compulsory") | the "Are lab sessions mandatory?" FAQ ranks first or near-first |

Out of scope for this pass (documented deferrals): an HTTP search endpoint, answer generation,
relevance cut-offs, ANN indexes, full-text search, and searching answer text.

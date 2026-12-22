# Test cases — Unified chatbot over FAQ, course and timetable (work item 009)

Automated coverage: `python manage.py test catalog`, which fakes the LLM and the embedding
provider and never touches the network.

- `catalog/tests/test_text_predicates.py` — the shared `CHARINDEX` predicates.
- `catalog/tests/test_course_search.py`, `catalog/tests/test_timetable_search.py` — the two
  new hybrid searches, each mirroring the FAQ suite.
- `catalog/tests/test_faq_agent.py` — the three-tool loop, history handling and tool payloads.

Cases TC-101 onwards are manual, run with a real `OPENROUTER_API_KEY` against a throwaway
database.

The requirement under test: **one** chatbot API that can answer from three data sources,
choosing tools itself, including questions that need more than one domain, and follow-up
questions that depend on the previous turn.

## Hybrid search (automated)

| ID | Case | Expected |
| --- | --- | --- |
| TC-101 | Empty or whitespace query | `[]`, no DB query |
| TC-102 | Course name prefix ("phys") | matching course returned without any vector |
| TC-103 | Word only in the description ("mechanics") | course returned via the text half |
| TC-104 | Word in neither column ("robots") | course returned via the vector half |
| TC-105 | Matched by both rankings | ranked first |
| TC-106 | Row with a `NULL` vector | still reachable by text, absent from the vector ranking |
| TC-107 | Embedding provider raises | text results still returned, ERROR logged |
| TC-108 | `limit=2` with five matches | exactly two rows |
| TC-109 | Both rankings run concurrently | a two-party barrier completes (real threads) |
| TC-110 | Timetable: course-name match | all that course's entries, `course` preloaded |
| TC-111 | Timetable: prefix match ordering | chronological (date, start) |
| TC-112 | Timetable: schedule-only wording ("afternoon") | entry found by the vector half only |

## Loop and tools (automated)

| ID | Case | Expected |
| --- | --- | --- |
| TC-120 | Tool schema | exactly `search_faqs`, `search_courses`, `search_timetables`; each requires `query` |
| TC-121 | One turn requests a course and a timetable call | both executed against their real selectors; two `role: tool` messages |
| TC-122 | Tool results are JSON-safe | fees as a string, date `YYYY-MM-DD`, times `HH:MM`, capacity as an int |
| TC-123 | History supplied | sent between the instructions and the new question, in order |
| TC-124 | History entry with a `system` role | `ValueError` before any model call |
| TC-125 | Model requests tools every turn | `AgentLoopLimitError` after `max_iterations` |
| TC-126 | Unknown tool / malformed JSON / missing `query` | `{"error": ...}` tool content, loop continues |
| TC-127 | A search raises | ERROR log, tool error content, loop continues |
| TC-128 | A search returns nothing | `{"results": [], "note": ...}` |
| TC-129 | Greeting | answered with no tool call |

## Manual (real model)

| ID | Case | Expected |
| --- | --- | --- |
| TC-140 | "How much is the Physics course?" | `search_courses` used; fee taken from the row |
| TC-141 | "When does the Mathematics class meet?" | `search_timetables` used; date and times from the row |
| TC-142 | "How much is Physics and when does it meet?" | both tools in one answer, no invented facts |
| TC-143 | Follow-up: "and what about the timetable?" with `history` | second call understands "it" from the history |
| TC-144 | "Hi" | direct answer, no search |
| TC-145 | "What is the canteen menu?" | honest "not in the catalog" answer, no invented facts |
| TC-146 | Bad API key | `OpenRouterError`, not a crash inside the loop |

Out of scope for this pass (documented deferrals): an HTTP chat endpoint (added later, see
`chat-api.md`), server-side
conversation storage, streaming, retries/backoff, and relevance cut-offs on search results.

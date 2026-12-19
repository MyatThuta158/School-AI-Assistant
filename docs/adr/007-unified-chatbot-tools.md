# ADR 007 — One chatbot, three search tools, and text matching without `LIKE`

- **Status:** Accepted
- **Date:** 2026-12-17
- **Work item:** 009
- **Builds on:** [ADR 005](005-faq-hybrid-search.md) (hybrid search),
  [ADR 006](006-agentic-faq-chatbot.md) (the agentic loop)

## Context

Item 008 shipped `answer_faq_question`: one function, one tool (`search` → `search_faqs`), one
domain. The school also has a course catalog and a class timetable, and a student's question
usually crosses domains ("how much is the Physics course and when does it meet?"). The task
required extending the chatbot to all three data sources **without** building a second chatbot,
a second loop or a per-domain API.

While building the course and timetable searches, the text half of every search turned out to
be unreliable on this project's SQL Server (2025, LocalDB): `LIKE` silently returns no rows for
some prefixes of a value that is definitely there. Measured on a fresh connection, with
parameters and with literals, independent of the database's case-insensitive collation:

| Pattern | Rows |
| --- | --- |
| `'Mathematics' LIKE 'Ma%'` | 1 |
| `'Mathematics' LIKE 'Math%'` | 1 |
| `'Mathematics' LIKE 'Mathe%'` | 1 |
| `'Mathematics' LIKE 'Maths%'` | **0** |
| `'Mathematics' LIKE 'Mathematics%'` | 1 |

`CHARINDEX('maths', 'Mathematics')` returns 0 for the same input, and a fresh table does the
same, so this is not a stale-plan or index problem: pattern matching itself disagrees with the
stored value on some inputs. A hybrid search whose text half loses rows would still "work" —
the vector half hides it — which is the worst failure mode for a test suite.

## Decisions

**1. Retrieval is one function per table, same shape.** `search_courses` and
`search_timetables` mirror `search_faqs`: public function, two private rankings (text, vector),
`ThreadPoolExecutor`, RRF fusion with `k = 60`, `MAX_SEARCH_LIMIT = 50`, failures logged as an
empty ranking. No shared base class or generic search engine: each table's text columns and
ordering differ, and duplicating ~100 lines three times is cheaper to read than a
four-parameter "hybrid engine" with per-table callbacks.

**2. The timetable has no free-text column, so its text half is the course name.** The row's
own words are the course title, so `_text_search` matches `course__course_name` (prefix first,
then substring) and orders chronologically; the vector half answers questions about the
schedule itself. The result set is `select_related("course")`, so serializing it for the model
costs no extra query.

**3. Text predicates use `CHARINDEX`, not `LIKE`.** `catalog/selectors/text_predicates.py`
holds three helpers — `starts_with`, `contains`, `contains_any` — each a single
`queryset.extra(where=[...])` with the term as a bound parameter. `CHARINDEX(term, column) = 1`
is still a seek over the leading index column (`ix_faq_question`, `ix_course_name`), so the
index still does its job; only the function differs. One module documents the reason, so no
selector has to repeat it.

**4. One loop, three tools.** `TOOL_DEFINITIONS` and `TOOL_HANDLERS` in
`catalog/services/faq_agent.py` gain the two new tools; the loop, exit conditions, error
handling and turn cap are untouched. `_query_result` is the shared tool body (validate
`query` → call the real selector → serialize → report empties), so a tool cannot drift from
the search it claims to run. The function keeps its name, `answer_faq_question`, because it is
the one entry point and renaming it would churn the only caller.

**5. Follow-ups reuse the same loop.** `answer_faq_question` takes optional `history`
(`{"role", "content"}` turns) that is inserted between the instructions and the new question,
and validated before any model call. Memory is still the caller's: the function returns the
answer and stores nothing, so a future endpoint can keep a session without the service
becoming stateful.

## Alternatives considered

- **A chatbot (or a loop) per domain.** Forbidden by the task and worse for users: the model
  cannot combine "fees and schedule" in one answer.
- **One generic `search(query, domain)` tool.** The model would have to guess a domain string;
  three named tools with distinct descriptions are what tool calling is designed for.
- **Rewriting the text half with `LIKE` and a CI collation.** Already the default and already
  wrong (see the table above).
- **Keeping `LIKE` and accepting the flakiness.** Rejected: it made the timetable tests fail
  for text that exists, and would have shipped a search that silently misses results.
- **Fetching full rows in the text pass.** The selectors return ids and load the window once
  with `in_bulk`, so RRF sees only what it needs.

## Consequences

- A new domain is a selector with the same shape plus one tool definition and one
  `TOOL_HANDLERS` entry; the loop does not change.
- `queryset.extra()` is a documented internal Django API. It is confined to
  `text_predicates.py`, which has its own tests, and it is the only way to bind a parameter in
  a raw `WHERE` clause through the ORM.
- Raw predicates need the joined table in the query. `timetable_search` filters
  `course__course_name__isnull=False` so Django adds the `Course` join the predicate
  references; the comment in place explains it.
- `CHARINDEX` treats `%`, `_` and `[` in the query as wildcards. A user typing `50%` matches
  rows containing `50` plus any run of characters. For a catalog search that is an acceptable
  fuzzy match; it is not a correctness guarantee for exact symbol searches.
- Cost per answered question is unchanged: 1 + N model calls, N bounded by
  `AGENT_MAX_ITERATIONS`, with at most `AGENT_TOOL_RESULT_LIMIT` rows per tool call.
- The `LIKE` anomaly is a server/platform issue, not something this repo can fix, so it is
  recorded here and in `text_predicates.py` rather than left to be rediscovered.

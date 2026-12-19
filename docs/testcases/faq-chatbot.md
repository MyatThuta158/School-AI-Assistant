# Test cases — Agentic FAQ chatbot (work item 008)

> Superseded for current behaviour by [`unified-chatbot.md`](unified-chatbot.md) (work item
> 009): the single tool `search` is now `search_faqs`, alongside `search_courses` and
> `search_timetables`. This file is kept as the record of what item 008 delivered.

Automated coverage: `python manage.py test catalog` (`catalog/tests/test_faq_agent.py`,
`catalog/tests/test_openrouter.py`), which fakes the LLM and never touches the network.
Case TC-010 onwards are manual, run against a throwaway database with a real
`OPENROUTER_API_KEY` and a tool-capable free model.

The requirement under test: one reusable function lets an LLM decide whether to call an FAQ
search tool, executes every requested call through `search_faqs`, feeds the results back, and
loops until a grounded final answer — bounded by a turn cap.

| ID | Case | Expected |
| --- | --- | --- |
| TC-001 | Fake LLM requests one `search` call, then answers | answer returned; tool payload has `faq_id`, `course_name`, `question`, `answer`; two LLM calls |
| TC-002 | One assistant turn requests two calls | both executed; two `role: tool` messages with matching `tool_call_id`s |
| TC-003 | Two separate turns request a call each | third LLM call sees system, user, assistant/tool pairs in order |
| TC-004 | Model requests tools on every turn | `AgentLoopLimitError` after `max_iterations` turns |
| TC-005 | Call with malformed JSON arguments | tool content `{"error": "Invalid JSON ..."}`; loop continues |
| TC-006 | Call to an unknown tool | tool content `{"error": "Unknown tool ..."}` |
| TC-007 | `search_faqs` raises | ERROR log; tool error content; loop continues |
| TC-008 | Search returns no FAQs | `{"results": [], "note": "No FAQ entries matched ..."}` |
| TC-009 | LLM provider raises | `OpenRouterError` reaches the caller |
| TC-010 | Real selector wiring: FAQ "Refund policy? / Two weeks." in DB | model receives the real FAQ row serialized from `search_faqs` |
| TC-011 | Blank question | `ValueError`, zero LLM calls |
| TC-012 | Model answers without tools | one LLM call, no search, answer returned |
| TC-013 | Assistant message empty and no tool calls | `AgentError` |
| TC-014 | `OPENROUTER_API_KEY` unset | `OpenRouterError` naming the env var |
| TC-015 | Client request parameters | model, messages, tools, `tool_choice="auto"`, timeout sent |
| TC-016 | Shown manually: "Hi" | direct greeting, no search tool call |
| TC-017 | Shown manually: "Can I get my money back?" | model calls `search` (possibly more than once) and answers from the refund FAQ |
| TC-018 | Shown manually: unanswerable question (e.g. "What is the canteen menu?") | honest "not in the FAQ catalog" answer; no invented facts |
| TC-019 | Shown manually: bad API key | clear `OpenRouterError`, not a crash inside the loop |

Out of scope for this pass (documented deferrals): an HTTP chat endpoint, conversation memory,
streaming, retries/backoff, and additional tools.

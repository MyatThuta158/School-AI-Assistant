# ADR 006 — The FAQ chatbot is an agentic tool-calling loop over Chat Completions

- **Status:** Accepted
- **Date:** 2026-12-17
- **Work item:** 008
- **Builds on:** [ADR 005](005-faq-hybrid-search.md) (`search_faqs` retrieval)

## Context

Work item 007 gave the catalog one retrieval function, `search_faqs`. The assistant needs an
LLM that decides *whether* and *what* to search, reads the results, maybe searches again, and
answers only from them. The task described an "existing OpenRouter client", but this branch
had none: no dependency, no settings, no module. The task also sketched the OpenAI
**Responses API** (`responses.create`, `function_call` items, `function_call_output`, `call_id`).

## Decision

**1. Add a small OpenRouter client instead of a new layer.** `catalog/services/openrouter.py`
wraps the official `openai` SDK pointed at OpenRouter's base URL. It owns configuration, the
provider call and error translation (`OpenRouterError`) and nothing else. `catalog/services/`
already holds external calls and use cases (the embedding provider lives there), so no new
application, package or abstraction is introduced. `openai==3.72.0` is the only new
dependency.

**2. Use Chat Completions, not the Responses API.** OpenRouter's compatibility surface is
`/chat/completions`. The Responses API is newer and not uniformly implemented by free
providers, so a free model could reject it. Chat Completions carries the same tool contract
in a different shape:

| Concept | Responses API (task sketch) | Chat Completions (used) |
| --- | --- | --- |
| Tool | `{"type": "function", "name": ...}` | `{"type": "function", "function": {"name": ...}}` |
| Model asks for a tool | output item `function_call` | `message.tool_calls[]` |
| Tool result | `function_call_output` + `call_id` | `{"role": "tool", "tool_call_id": ...}` |
| Final answer | `message` item content | `message.content` |

The tool name, description and `query` parameter contract match the requested schema exactly.

**3. The loop is explicit, capped and modular.** `catalog/services/faq_agent.py` exposes one
function, `answer_faq_question(question, *, client=None, max_iterations=None)`. Each turn:
send messages → if `tool_calls` exist, append the assistant message, execute **every** call
through `search_faqs`, append one `role: tool` message per call → repeat. It stops on the
first plain-content answer or raises `AgentLoopLimitError` after `AGENT_MAX_ITERATIONS`
(default 6) turns. Tools live in one `TOOL_HANDLERS` mapping, so another tool is one entry.

**4. Tool failures are data, not exceptions.** Malformed JSON, an unknown tool name, a missing
`query` and a `search_faqs` exception each become `{"error": ...}` tool content so the model
can recover. An empty result is `{"results": [], "note": ...}`, so the model can answer that
it does not know instead of inventing an answer.

**5. Model choice is configuration.** The default is `z-ai/glm-5.3:free`, a current OpenRouter
free model whose supported parameters include `tools` and `tool_choice` (checked against
`/api/v1/models`). `OPENROUTER_MODEL` overrides it. The API key is optional at startup so the
CRUD API and the offline suite run without it; a missing key is raised only when a chat is
attempted.

**6. No HTTP route, no persistence.** The milestone is a reusable loop. A future endpoint calls
`answer_faq_question`; conversation storage is a separate design.

## Alternatives considered

- **Responses API as sketched.** Rejected: not reliably available through OpenRouter for free
  models; the loop would break on providers that only implement Chat Completions.
- **SDK agents helper.** Hides the loop and its cap, and adds surface we do not need. Rejected.
- **Forcing a search before every answer.** Contradicts "do not force the LLM to search"; a
  greeting would cost a database scan and a model round-trip. Rejected.
- **Hardcoding "not found" answers.** Forbidden by the task and by the grounding rule; the
  system prompt does that job instead.

## Consequences

- Every answered question costs 1 + N model calls (N = tool-calling turns). A cap of 6 bounds
  worst-case latency and cost.
- Free OpenRouter models are rate-limited and occasionally unavailable; the client raises
  `OpenRouterError` and logs the provider traceback (never the key or the user's text).
- The loop assumes the provider returns tool calls in the standard Chat Completions shape.
  Tests fake that shape, so a provider-specific difference would surface as a tool error or a
  direct answer, not a crash.
- No conversation memory: each call is one question. Follow-up support needs a later item.

> **Updated by [ADR 007](007-unified-chatbot-tools.md) (work item 009):** the loop now offers
> three tools (`search_faqs`, `search_courses`, `search_timetables`) and accepts optional
> `history` turns, so a caller can send follow-up questions without the service storing
> anything. The loop, the cap and the error handling described above are unchanged.

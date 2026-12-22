# ADR 008 — A stateless chat endpoint for logged-in users

- **Status:** Proposed (who may call it awaits confirmation)
- **Date:** 2026-12-22
- **Work item:** 010
- **Builds on:** [ADR 007](007-unified-chatbot-tools.md)

## Context

The chatbot was only a Python function. Exposing it over HTTP lets callers spend the project's
OpenRouter quota and sends their text to a third party, which the public catalog reads do not.

## Decisions

1. **`POST /api/v1/chat/` is an `APIView`.** It is one action, not a CRUD resource, so
   [ADR 001](001-catalog-api-viewsets.md)'s ViewSets do not fit.
2. **Any logged-in user, 10 questions a minute each.** `CHAT_THROTTLE_RATE` changes the rate.
3. **Stateless.** The client sends `history`; only `user` and `assistant` roles are accepted, so
   it cannot add system instructions. Question, turn and history sizes are capped.
4. **Errors are generic.** `503` for an unavailable model, `502` for no usable answer. Details go
   to the log, because the cause can name configuration.

## Alternatives considered

- **Public access.** Easiest for site visitors, but anyone could drain the quota. It would need
  per-IP limits and a global cap.
- **Staff only.** Safest, but the chatbot is meant for students.

## Consequences

- Students need accounts, and the only login page today is the staff-only admin. A student
  login or token authentication is needed before they can use this.
- Throttle counters use Django's default in-memory cache, so each server process counts
  separately. Production needs a shared `CACHES` backend for a strict limit.
- A request holds a worker while the model runs: up to `AGENT_MAX_ITERATIONS` calls, each with
  its own `OPENROUTER_TIMEOUT` and the OpenAI client's automatic retries.
- A client can forge `assistant` turns in `history`. This affects only its own answer.

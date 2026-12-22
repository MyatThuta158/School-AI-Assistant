# Test Cases: Chat API

- **Module:** Chat API
- **Layer(s):** API
- **Last updated:** 2026-12-22
- **Ticket format:** Local work item ID (`.scratch/<id>-<slug>/`)
- **Related ADR:** ADR-008

All cases send `POST /api/v1/chat/` unless stated. Run the automated ones with
`python manage.py test catalog.tests.api.test_chat`.

## Test case index

| ID | Ticket | Title | Status |
|---|---|---|---|
| TC-CHT-001 | 010 | Answer a question for a logged-in user | Automated |
| TC-CHT-002 | 010 | Pass earlier turns to the agent | Automated |
| TC-CHT-003 | 010 | Reject an anonymous caller | Automated |
| TC-CHT-004 | 010 | Reject a session request without a CSRF token | Automated |
| TC-CHT-005 | 010 | Reject invalid or oversized input | Automated |
| TC-CHT-006 | 010 | Limit questions per user | Automated |
| TC-CHT-007 | 010 | Report a missing API key safely | Automated |
| TC-CHT-008 | 010 | Report an LLM outage | Automated |
| TC-CHT-009 | 010 | Report that no answer was produced | Automated |
| TC-CHT-010 | 010 | List the endpoint in the API docs | Automated |
| TC-CHT-011 | 010 | Answer with the real model | Draft |

---

## TC-CHT-001: Answer a question for a logged-in user

- **Ticket:** 010
- **Acceptance criteria:** AC-1
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_logged_in_user_gets_an_answer`

**Description**
Answer a question for a logged-in user.

**Precondition**
- Logged in as `student.dummy`; LLM faked to answer "It costs 1200."

**Steps**
1. Send `{"question": "How much is Mathematics?"}`.

**Expected result**
- `200` with `{"answer": "It costs 1200."}`.

---

## TC-CHT-002: Pass earlier turns to the agent

- **Ticket:** 010
- **Acceptance criteria:** AC-2
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_endpoint_runs_the_real_agent`

**Description**
Pass earlier turns to the agent.

**Precondition**
- Logged in; LLM client faked.

**Steps**
1. Send a question with one `user` and one `assistant` turn in `history`.

**Expected result**
- `200`; the model receives both turns, in order, before the new question.

---

## TC-CHT-003: Reject an anonymous caller

- **Ticket:** 010
- **Acceptance criteria:** AC-3
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_anonymous_is_rejected_without_calling_the_llm`

**Description**
Reject an anonymous caller.

**Precondition**
- Not logged in.

**Steps**
1. Send a valid question.

**Expected result**
- `403`; the LLM is not called.

---

## TC-CHT-004: Reject a session request without a CSRF token

- **Ticket:** 010
- **Acceptance criteria:** AC-3
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_session_login_requires_a_csrf_token`

**Description**
Reject a session request without a CSRF token.

**Precondition**
- Logged in by session cookie.

**Steps**
1. Send a valid question without `X-CSRFToken`.

**Expected result**
- `403`; the LLM is not called.

---

## TC-CHT-005: Reject invalid or oversized input

- **Ticket:** 010
- **Acceptance criteria:** AC-4
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_invalid_input_is_400_without_calling_the_llm`

**Description**
Reject invalid or oversized input.

**Precondition**
- Logged in.

**Steps**
1. Send, one at a time: no question; a blank question; a 1,001-character question; a `system` turn; 21 turns; a 4,001-character turn.

**Expected result**
- `400` each time; the LLM is not called.

---

## TC-CHT-006: Limit questions per user

- **Ticket:** 010
- **Acceptance criteria:** AC-5
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_rate_limit_is_per_user`

**Description**
Limit questions per user.

**Precondition**
- Limit set to `2/min`; two users.

**Steps**
1. Send three questions as the first user, then one as the second.

**Expected result**
- First user: `200`, `200`, `429`. Second user: `200`.

---

## TC-CHT-007: Report a missing API key safely

- **Ticket:** 010
- **Acceptance criteria:** AC-6
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_missing_key_is_503_and_does_not_leak_configuration`

**Description**
Report a missing API key safely.

**Precondition**
- Logged in; API key blank.

**Steps**
1. Send a valid question.

**Expected result**
- `503`; the body does not contain `OPENROUTER`; an ERROR is logged.

---

## TC-CHT-008: Report an LLM outage

- **Ticket:** 010
- **Acceptance criteria:** AC-6
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_provider_outage_is_503`

**Description**
Report an LLM outage.

**Precondition**
- Logged in; provider call fails.

**Steps**
1. Send a valid question.

**Expected result**
- `503`; an ERROR is logged.

---

## TC-CHT-009: Report that no answer was produced

- **Ticket:** 010
- **Acceptance criteria:** AC-6
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_agent_without_an_answer_is_502`

**Description**
Report that no answer was produced.

**Precondition**
- Logged in; agent hits its turn limit.

**Steps**
1. Send a valid question.

**Expected result**
- `502`; an ERROR is logged.

---

## TC-CHT-010: List the endpoint in the API docs

- **Ticket:** 010
- **Acceptance criteria:** AC-7
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `catalog.tests.api.test_chat.ChatTests.test_endpoint_is_in_the_openapi_schema`

**Description**
List the endpoint in the API docs.

**Precondition**
- None.

**Steps**
1. Send `GET /api/schema/?format=json`.

**Expected result**
- `paths` contains `POST /api/v1/chat/`.

---

## TC-CHT-011: Answer with the real model

- **Ticket:** 010
- **Acceptance criteria:** AC-1
- **Type:** Manual
- **Status:** Draft
- **Automated test:** None (manual)

**Description**
Answer with the real model.

**Precondition**
- Throwaway database with dummy courses; real API key; logged in through `/admin/`.

**Steps**
1. In `/api/docs/`, run `POST /api/v1/chat/` asking the fee of a seeded course.

**Expected result**
- `200`; the answer states the seeded fee.

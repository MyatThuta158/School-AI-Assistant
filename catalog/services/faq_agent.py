"""The unified agentic chatbot: let the model pick tools, then answer from their results.

The loop is deliberately small and provider-agnostic:

    user question -> model -> tool call(s) -> search_* selectors -> results -> model -> answer

Three domain tools are offered at once (FAQ, course, timetable); the model decides which
ones a question needs, including more than one. It keeps the conversation in memory for one
call and optionally accepts earlier turns so follow-up questions keep context. Persistence,
HTTP routing and streaming are separate concerns.
"""

import json
import logging
from collections.abc import Callable, Iterable
from datetime import date, datetime, time
from typing import Any, Protocol

from django.conf import settings

from catalog.selectors.course_search import search_courses
from catalog.selectors.faq_search import search_faqs
from catalog.selectors.timetable_search import search_timetables

logger = logging.getLogger(__name__)

FAQ_TOOL_NAME = "search_faqs"
COURSE_TOOL_NAME = "search_courses"
TIMETABLE_TOOL_NAME = "search_timetables"


def _tool(name: str, description: str, what: str) -> dict[str, Any]:
    """One tool definition. Chat Completions nests the function object."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": f"Search query text to look up in the {what}.",
                    }
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _tool(
        FAQ_TOOL_NAME,
        "Search the FAQ database for entries matching the given query.",
        "FAQ database",
    ),
    _tool(
        COURSE_TOOL_NAME,
        "Search the course catalog by course name, description, type or topic. Returns "
        "name, type, fees and description.",
        "course catalog",
    ),
    _tool(
        TIMETABLE_TOOL_NAME,
        "Search class timetable entries by course name, date, time or topic. Returns the "
        "class date, start and end time, capacity and course name.",
        "class timetable",
    ),
]

_INSTRUCTIONS = """You are the School AI Assistant, a helpful school catalog assistant.

Answer the user's question using the tools you have:
- `search_faqs`: school policies, rules, requirements and general questions.
- `search_courses`: course details such as name, type, fees and description.
- `search_timetables`: when classes happen, their times and capacity.

Pick whichever tools the question needs. One question may need several tools or several
calls; refine the query based on what earlier results returned.

Rules:
- Ground every catalog fact (fees, policies, schedules, requirements, course details) in the
  tool results you received. Do not invent, guess or fill gaps with general knowledge.
- If the results are empty or do not answer the question, say plainly that you do not have
  that information in the school catalog. Suggest contacting the school if appropriate.
- Do not search for greetings or questions you can answer without catalog facts.
- Keep the final answer concise and natural. Do not mention tool names, JSON or internal IDs.
"""


class AgentError(RuntimeError):
    """The agent could not produce an answer."""


class AgentLoopLimitError(AgentError):
    """The model kept requesting tools past the configured turn limit."""


class ChatClient(Protocol):
    """The one method the loop needs from a chat client (real or fake)."""

    def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> Any: ...


def answer_faq_question(
    question: str,
    *,
    history: Iterable[dict[str, str]] | None = None,
    client: ChatClient | None = None,
    max_iterations: int | None = None,
) -> str:
    """Answer ``question`` through the agentic loop over the FAQ, course and timetable tools.

    ``history`` carries earlier turns so follow-up questions keep context; it is a sequence of
    ``{"role": "user" | "assistant", "content": str}`` messages in chronological order. The
    assistant's new answer is returned, not stored: the caller appends it to its own history.

    ``client`` is injectable for tests and future providers; production callers omit it and
    get an ``OpenRouterClient``. ``max_iterations`` caps LLM turns, not individual tool calls:
    one turn may execute several calls.

    Raises ``ValueError`` for a blank question, ``AgentLoopLimitError`` when the cap is hit
    without a final answer, ``AgentError`` for an unusable empty response, and
    ``OpenRouterError`` when the model provider cannot be reached.
    """
    question = (question or "").strip()
    if not question:
        raise ValueError("A question is required.")

    if client is None:
        # Imported here so tests can import the agent without constructing a provider.
        from catalog.services.openrouter import OpenRouterClient

        client = OpenRouterClient()

    cfg = getattr(settings, "LLM", {})
    turns = int(
        max_iterations if max_iterations is not None else cfg.get("MAX_ITERATIONS", 6)
    )
    turns = max(1, turns)

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _INSTRUCTIONS},
        *_history_messages(history),
        {"role": "user", "content": question},
    ]

    for _turn in range(turns):
        message = client.chat(messages, tools=TOOL_DEFINITIONS)
        tool_calls = list(getattr(message, "tool_calls", None) or [])

        if not tool_calls:
            content = _content_text(getattr(message, "content", None))
            if not content:
                raise AgentError("The language model returned no answer.")
            return content

        messages.append(_assistant_message(message, tool_calls))
        for index, call in enumerate(tool_calls):
            name, arguments = _call_parts(call)
            result = execute_tool_call(name, arguments)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": _call_id(call, index),
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )

    raise AgentLoopLimitError(
        f"The model did not produce a final answer within {turns} turn(s)."
    )


def _assistant_message(message: Any, tool_calls: list[Any]) -> dict[str, Any]:
    """The assistant turn the API requires before its tool results are appended."""
    return {
        "role": "assistant",
        "content": _content_text(getattr(message, "content", None)),
        "tool_calls": [
            {
                "id": _call_id(call, index),
                "type": "function",
                "function": {
                    "name": _call_parts(call)[0],
                    "arguments": _call_parts(call)[1],
                },
            }
            for index, call in enumerate(tool_calls)
        ],
    }


def execute_tool_call(name: str, arguments: str) -> dict[str, Any]:
    """Run one tool call and always return a JSON-serializable dict for the model.

    Unknown tools, malformed JSON, wrong argument shapes and a failing selector come back as
    ``{"error": ...}`` so the model can recover or explain, never as an exception here.
    """
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        return {
            "error": f"Unknown tool {name!r}. Available tools: {', '.join(TOOL_HANDLERS)}."
        }

    try:
        parsed = json.loads(arguments or "{}")
    except (json.JSONDecodeError, TypeError):
        return {"error": f"Invalid JSON arguments for tool {name!r}."}

    if not isinstance(parsed, dict):
        return {"error": f"Arguments for tool {name!r} must be a JSON object."}

    return handler(parsed)


def _query_result(
    arguments: dict[str, Any],
    label: str,
    search: Callable[..., list[Any]],
    serialize: Callable[[Any], dict[str, Any]],
) -> dict[str, Any]:
    """Shared shape for every search tool: parse the query, search, serialize, report empties."""
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        return {"error": "The search tool requires a non-empty string query."}

    limit = int(getattr(settings, "LLM", {}).get("TOOL_RESULT_LIMIT", 5))
    try:
        rows = search(query.strip(), limit=limit)
    except Exception:
        logger.exception("%s search tool failed for query %r.", label, query)
        return {"error": f"The {label} search failed. Please try again."}

    if not rows:
        return {"results": [], "note": f"No {label} entries matched this query."}
    return {"results": [serialize(row) for row in rows]}


def _search_faqs_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    return _query_result(arguments, "FAQ", search_faqs, _serialize_faq)


def _search_courses_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    return _query_result(arguments, "course", search_courses, _serialize_course)


def _search_timetables_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    return _query_result(
        arguments, "timetable", search_timetables, _serialize_timetable
    )


# One entry per tool. A new data source is one definition plus one entry here.
TOOL_HANDLERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    FAQ_TOOL_NAME: _search_faqs_tool,
    COURSE_TOOL_NAME: _search_courses_tool,
    TIMETABLE_TOOL_NAME: _search_timetables_tool,
}


def _serialize_faq(faq: Any) -> dict[str, str]:
    """Only what the model needs; never the embedding or internal query metadata."""
    return {
        "faq_id": str(faq.faq_id),
        "course_id": str(faq.course_id),
        "course_name": faq.course.course_name,
        "question": faq.faq_question,
        "answer": faq.faq_answer,
    }


def _serialize_course(course: Any) -> dict[str, Any]:
    return {
        "course_id": str(course.course_id),
        "course_name": course.course_name,
        "course_type": course.course_type,
        # str(), not float(): the JSON keeps the exact stored decimal.
        "course_fees": str(course.course_fees),
        "course_description": course.course_description,
    }


def _serialize_timetable(entry: Any) -> dict[str, Any]:
    return {
        "class_timetable_id": str(entry.class_timetable_id),
        "course_id": str(entry.course_id),
        "course_name": entry.course.course_name,
        "date": _format_timetable_date(entry.class_timetable_date),
        "from": _format_timetable_time(entry.class_timetable_from),
        "to": _format_timetable_time(entry.class_timetable_to),
        "max_student": entry.class_timetable_max_student,
    }


def _format_timetable_date(value: Any) -> str:
    """ISO date for the model; plain values pass through so the tool never raises."""
    return f"{value:%Y-%m-%d}" if isinstance(value, date | datetime) else str(value)


def _format_timetable_time(value: Any) -> str:
    """``HH:MM`` for the model; plain values pass through so the tool never raises."""
    return f"{value:%H:%M}" if isinstance(value, time) else str(value)


def _history_messages(history: Iterable[dict[str, str]] | None) -> list[dict[str, str]]:
    """Validate earlier turns to the two roles the model accepts for past conversation."""
    if not history:
        return []

    messages: list[dict[str, str]] = []
    for turn in history:
        role = turn.get("role")
        content = turn.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            raise ValueError(
                'History entries need {"role": "user" | "assistant", "content": str}.'
            )
        messages.append({"role": role, "content": content})
    return messages


def _call_id(call: Any, index: int) -> str:
    value = _get(call, "id")
    return str(value) if value else f"tool_call_{index}"


def _call_parts(call: Any) -> tuple[str, str]:
    function = _get(call, "function") or {}
    name = _get(function, "name") or ""
    arguments = _get(function, "arguments") or "{}"
    return str(name), str(arguments)


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        ]
        return "".join(parts).strip()
    return ""


def _get(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)

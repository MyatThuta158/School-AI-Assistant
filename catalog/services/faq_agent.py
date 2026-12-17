"""The agentic FAQ loop: let the model decide when to search, then answer from the results.

The loop is deliberately small and provider-agnostic:

    user question -> model -> tool call(s) -> search_faqs -> tool results -> model -> answer

It keeps the whole conversation in memory for one call. Persistence, HTTP routing and
streaming are separate concerns (and out of scope for work item 008). The model can call the
search tool zero, one or several times; each turn's calls are all executed before the next
model turn.
"""

import json
import logging
from collections.abc import Callable
from typing import Any, Protocol

from django.conf import settings

from catalog.selectors.faq_search import search_faqs

logger = logging.getLogger(__name__)

SEARCH_TOOL_NAME = "search"

# Chat Completions nests the function object; the name/description/parameters match the
# requested tool contract. A future tool is one more entry in TOOL_HANDLERS.
SEARCH_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": SEARCH_TOOL_NAME,
        "description": "Search the FAQ database for entries matching the given query.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query text to look up in the FAQ database.",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}

_INSTRUCTIONS = """You are the School AI Assistant, a helpful school catalog assistant.

Answer the user's question. When you need facts from the school's FAQ catalog, call the
`search` tool with a focused query. You may call it more than once, and you may refine the
query based on what earlier results returned.

Rules:
- Ground every catalog fact (fees, policies, schedules, requirements, course details) in the
  FAQ results you received. Do not invent, guess or fill gaps with general knowledge.
- If the results are empty or do not answer the question, say plainly that you do not have
  that information in the school FAQ catalog. Suggest contacting the school if appropriate.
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
    client: ChatClient | None = None,
    max_iterations: int | None = None,
) -> str:
    """Answer ``question`` through an agentic FAQ search loop.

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
        {"role": "user", "content": question},
    ]

    for _turn in range(turns):
        message = client.chat(messages, tools=[SEARCH_TOOL])
        tool_calls = list(getattr(message, "tool_calls", None) or [])

        if not tool_calls:
            content = _content_text(getattr(message, "content", None))
            if not content:
                raise AgentError("The language model returned no answer.")
            return content

        messages.append(_assistant_message(message, tool_calls))
        for index, call in enumerate(tool_calls):
            name, arguments = _call_parts(call)
            result = _execute_tool_call(name, arguments)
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


def _execute_tool_call(name: str, arguments: str) -> dict[str, Any]:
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


def _search_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        return {"error": "The search tool requires a non-empty string query."}

    limit = int(getattr(settings, "LLM", {}).get("TOOL_RESULT_LIMIT", 5))
    try:
        faqs = search_faqs(query.strip(), limit=limit)
    except Exception:
        logger.exception("FAQ search tool failed for query %r.", query)
        return {"error": "The FAQ search failed. Please try again."}

    results = [_serialize_faq(faq) for faq in faqs]
    if not results:
        return {"results": [], "note": "No FAQ entries matched this query."}
    return {"results": results}


TOOL_HANDLERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    SEARCH_TOOL_NAME: _search_tool,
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

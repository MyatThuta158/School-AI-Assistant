"""A thin OpenRouter client for the FAQ chatbot.

OpenRouter exposes the OpenAI-compatible ``/chat/completions`` endpoint, so the official
OpenAI SDK is enough. This module owns only three things the agent loop should not know
about: configuration, the provider call, and translating SDK failures into one project
error. It deliberately does not import or know the FAQ selector (see ``faq_agent.py``).
"""

import logging
from typing import Any

from django.conf import settings
from openai import OpenAI, OpenAIError

logger = logging.getLogger(__name__)


class OpenRouterError(RuntimeError):
    """The model could not be reached or returned no usable response."""


class OpenRouterClient:
    """One chat-completions call against OpenRouter's OpenAI-compatible API."""

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        client: Any | None = None,
    ) -> None:
        cfg = dict(config if config is not None else getattr(settings, "LLM", {}))
        self.api_key = cfg.get("API_KEY", "")
        self.model = cfg.get("MODEL") or "z-ai/glm-5.3:free"
        self.base_url = cfg.get("BASE_URL") or "https://openrouter.ai/api/v1"
        self.timeout = float(cfg.get("TIMEOUT") or 60)
        self.site_url = cfg.get("SITE_URL", "")
        self.app_name = cfg.get("APP_NAME", "")
        self._client = client

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Any:
        """Return the assistant message for ``messages``, allowing tool calls.

        Raises ``OpenRouterError`` when the key is missing, the SDK call fails, or the
        response contains no choice. The caller can treat this as a model-unavailable
        condition rather than a bug in the agent loop.
        """
        client = self._get_client()

        try:
            completion = client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                timeout=self.timeout,
            )
        except OpenAIError as exc:
            logger.exception("OpenRouter chat request failed for model %s.", self.model)
            raise OpenRouterError(
                "The language model is unavailable. Please try again shortly."
            ) from exc

        try:
            return completion.choices[0].message
        except (AttributeError, IndexError, TypeError) as exc:
            logger.exception("OpenRouter returned a response without a usable choice.")
            raise OpenRouterError(
                "The language model returned an empty response. Please try again."
            ) from exc

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise OpenRouterError(
                "OPENROUTER_API_KEY is not set. Add it to .env to use the FAQ chatbot."
            )

        headers: dict[str, str] = {}
        if self.site_url:
            headers["HTTP-Referer"] = self.site_url
        if self.app_name:
            headers["X-Title"] = self.app_name

        kwargs: dict[str, Any] = {
            "api_key": self.api_key,
            "base_url": self.base_url,
            "timeout": self.timeout,
        }
        if headers:
            kwargs["default_headers"] = headers

        self._client = OpenAI(**kwargs)
        return self._client

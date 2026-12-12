"""OpenAI-compatible HTTP embeddings provider, for deployments that want hosted quality.

Speaks the de-facto standard ``POST {API_BASE}/embeddings`` request/response shape
(same as api.openai.com, Ollama's OpenAI endpoint, vLLM, LM Studio, ...). Requires
``EMBEDDING_API_BASE`` and ``EMBEDDING_API_KEY``; the configured model must emit
vectors of EMBEDDING_DIMENSION floats (the Embedding table stores 384 -- see
docs/adr/002-vector-storage.md before pointing this at a different model).
"""

import logging
import time
from collections.abc import Sequence
from typing import Any

import requests
from django.core.exceptions import ImproperlyConfigured

from catalog.embeddings.base import EmbeddingProvider

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 30


class HttpEmbeddingProvider(EmbeddingProvider):
    """Embeds via a remote API with the OpenAI-compatible /embeddings shape."""

    name = "http"

    def __init__(self, config: dict[str, Any]) -> None:
        self.model = config.get("MODEL") or ""
        self.api_base = (config.get("API_BASE") or "").rstrip("/")
        self.api_key = config.get("API_KEY") or ""
        if not self.api_base or not self.api_key or not self.model:
            missing = [
                key
                for key, value in (
                    ("EMBEDDING_API_BASE", self.api_base),
                    ("EMBEDDING_API_KEY", self.api_key),
                    ("EMBEDDING_MODEL", self.model),
                )
                if not value
            ]
            raise ImproperlyConfigured(
                f"EMBEDDINGS['PROVIDER'] is 'http' but {', '.join(missing)} "
                "is empty. Set it in .env (see .env.example)."
            )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One request for the whole batch. Failures propagate to the caller as exceptions."""
        started = time.monotonic()
        response = requests.post(
            f"{self.api_base}/embeddings",
            json={"model": self.model, "input": list(texts)},
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        # Callers feed responses to a distant service; the duration is worth a log line.
        logger.info(
            "Embedded %d text(s) via %s/embeddings in %.2fs.",
            len(texts),
            self.api_base,
            time.monotonic() - started,
        )
        # The API answers with a shuffled-ish list; order explicitly by "index".
        items = sorted(response.json()["data"], key=lambda item: item["index"])
        return [list(item["embedding"]) for item in items]

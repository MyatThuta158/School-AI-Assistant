"""The provider interface and the settings-driven factory.

Providers are chosen per call by ``get_provider()``, never imported at module load time:
``local`` pulls in torch (a heavy import) and ``http`` is only wanted when configured.
"""

import logging
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any, ClassVar

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)

# The VECTOR(384) column in migration 0004 hardcodes this value, so it lives here as a
# single constant the SQL never has to interpolate. all-MiniLM-L6-v2 produces 384 floats.
EMBEDDING_DIMENSION = 384

PROVIDER_CHOICES = ("local", "http", "fake")


class EmbeddingProvider(ABC):
    """One contract: embed N texts, return N vectors of EMBEDDING_DIMENSION floats."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    @abstractmethod
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector per input text, in input order."""

    name: ClassVar[str] = ""  # set by each implementation for log lines


def get_provider(config: dict[str, Any] | None = None) -> EmbeddingProvider:
    """Build the provider named by EMBEDDINGS["PROVIDER"] (read per call, so tests can override)."""
    cfg = dict(config if config is not None else getattr(settings, "EMBEDDINGS", {}))
    provider = cfg.get("PROVIDER", "")

    if provider == "local":
        from catalog.embeddings.local_model import LocalModelProvider

        return LocalModelProvider(cfg)
    if provider == "http":
        from catalog.embeddings.http_api import HttpEmbeddingProvider

        return HttpEmbeddingProvider(cfg)
    if provider == "fake":
        from catalog.embeddings.fake import FakeProvider

        return FakeProvider(cfg)

    raise ImproperlyConfigured(
        f"EMBEDDINGS['PROVIDER'] is {provider!r}; expected one of {PROVIDER_CHOICES}. "
        "Set EMBEDDING_PROVIDER in .env (see .env.example)."
    )


def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    """Embed texts with the configured provider and enforce the dimension contract.

    Raises whatever the provider raises (provider-down, bad key, wrong model): callers
    decide whether that is fatal (management command) or log-and-heal (CRUD sync hook).
    """
    provider = get_provider()
    vectors = provider.embed(list(texts))

    if len(vectors) != len(texts):
        raise RuntimeError(
            f"Embedding provider {provider.name!r} returned {len(vectors)} vectors "
            f"for {len(texts)} texts."
        )
    for vector in vectors:
        if len(vector) != EMBEDDING_DIMENSION:
            raise RuntimeError(
                f"Embedding provider {provider.name!r} returned a {len(vector)}-float vector; "
                f"the Embedding table stores {EMBEDDING_DIMENSION}. Point EMBEDDINGS['MODEL'] at a "
                "model with that dimension (see docs/adr/002-vector-storage.md for the "
                "dimension-change procedure)."
            )
    return vectors

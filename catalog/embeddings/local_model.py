"""Local embeddings with sentence-transformers: offline, key-free, the default provider.

The model downloads on first use and is then cached on disk. Because loading a model
is expensive, the loaded instance is cached per model name in a module-level dict --
``get_provider()`` builds a fresh provider object per call, but they share that cache.
"""

import logging
from collections.abc import Sequence
from typing import Any

from catalog.embeddings.base import EmbeddingProvider

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "all-MiniLM-L6-v2"

# Loaded models, keyed by model name, so the process pays the load cost once.
_loaded_models: dict[str, Any] = {}


class LocalModelProvider(EmbeddingProvider):
    name = "local"

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self.model_name = config.get("MODEL") or DEFAULT_MODEL

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._model()
        vectors = model.encode(
            list(texts),
            # Unit vectors: cosine distance then equals VECTOR_DISTANCE('cosine', ...) exactly.
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return [vector.tolist() for vector in vectors]

    def _model(self):
        """Import lazily so merely configuring this provider never drags in torch."""
        if self.model_name not in _loaded_models:
            # Local import: sentence-transformers pulls in torch and transformers -- the
            # heavy load path is opt-in by choosing this provider, not by importing the package.
            from sentence_transformers import SentenceTransformer

            logger.info(
                "Loading local embedding model %r (downloads it on first use).",
                self.model_name,
            )
            _loaded_models[self.model_name] = SentenceTransformer(self.model_name)
        return _loaded_models[self.model_name]

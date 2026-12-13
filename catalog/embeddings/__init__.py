"""Embedding providers: turn texts into fixed-length vectors for the catalog rows.

Two interchangeable implementations, selected by the ``EMBEDDINGS`` settings dict:

* ``local`` -- the default. ``sentence-transformers`` MiniLM model, offline and key-free.
* ``fake``  -- deterministic hash vectors for tests and CI: no network, no model download.

``http`` (work item 005's OpenAI-compatible API provider) was deleted with the design it
served; see ``docs/adr/003-embeddings-per-catalog-row.md``.

Call ``embed_texts`` (not the provider classes) -- it applies the one contract every
implementation must satisfy: one vector per input text, always ``EMBEDDING_DIMENSION``
floats long. The factory reads settings per call, so ``override_settings`` works in tests.
"""

from catalog.embeddings.base import (
    EMBEDDING_DIMENSION,
    EmbeddingProvider,
    embed_texts,
    get_provider,
)

__all__ = ["EMBEDDING_DIMENSION", "EmbeddingProvider", "embed_texts", "get_provider"]

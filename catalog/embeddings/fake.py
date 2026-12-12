"""Deterministic fake embeddings for tests and CI: no network, no model download.

Two texts share a word -> their vectors point the same way: each token is hashed into
one high-dimensional coordinate, and a text is the sum of its token coordinates,
renormalised to unit length. Tests can therefore assert *ranking* (the refund FAQ
outranks unrelated rows for a refund query), not just equality.

The hash is over the token, not the whole text, so different word orders with the same
words compare equal at distance 0 -- fine for a fake; ranking quality comes from the
real provider, not this one.
"""

import hashlib
import math
import re
from collections.abc import Sequence

from catalog.embeddings.base import EMBEDDING_DIMENSION, EmbeddingProvider

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


class FakeProvider(EmbeddingProvider):
    """Same text in -> same vector out, forever and on every machine."""

    name = "fake"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    @staticmethod
    def _embed_one(text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSION
        for token in _tokenize(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            # Two coordinates per token with different weights: shared vocabulary then
            # dominates the direction, while a single token can still collide only by luck.
            primary = int.from_bytes(digest[0:4], "big") % EMBEDDING_DIMENSION
            secondary = int.from_bytes(digest[4:8], "big") % EMBEDDING_DIMENSION
            vector[primary] += 1.0
            vector[secondary] += 0.5

        if not any(vector):
            # No tokens at all (e.g. "--"): still a valid unit vector, cosine stays defined.
            vector[0] = 1.0
            return vector

        norm = math.sqrt(sum(component * component for component in vector))
        return [component / norm for component in vector]

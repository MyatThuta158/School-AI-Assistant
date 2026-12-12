"""Provider interface: selection, the fake implementation's guarantees, the HTTP shape."""

from unittest import mock

from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, override_settings

from catalog.embeddings import EMBEDDING_DIMENSION, embed_texts, get_provider
from catalog.embeddings.base import EmbeddingProvider
from catalog.embeddings.fake import FakeProvider
from catalog.embeddings.http_api import HttpEmbeddingProvider
from catalog.embeddings.local_model import LocalModelProvider

FAKE = {"PROVIDER": "fake", "MODEL": "x", "API_BASE": "", "API_KEY": ""}
HTTP = {
    "PROVIDER": "http",
    "MODEL": "embed-v1",
    "API_BASE": "https://embed.local/v1",
    "API_KEY": "k",
}


class ProviderSelectionTests(TestCase):
    def test_fake_provider_is_selected_by_settings(self):
        with override_settings(EMBEDDINGS=FAKE):
            self.assertIsInstance(get_provider(), FakeProvider)

    def test_unknown_provider_fails_loudly(self):
        with override_settings(EMBEDDINGS={**FAKE, "PROVIDER": "wat"}):
            with self.assertRaises(ImproperlyConfigured) as ctx:
                get_provider()
            self.assertIn("wat", str(ctx.exception))
            # The error must tell the deployer where the fix lives.
            self.assertIn("EMBEDDING_PROVIDER", str(ctx.exception))

    def test_local_and_http_names_resolve_to_their_classes(self):
        # Built, never run: running local would download a model, http would hit the network.
        with override_settings(EMBEDDINGS={**FAKE, "PROVIDER": "local"}):
            self.assertIsInstance(get_provider(), LocalModelProvider)
        with override_settings(EMBEDDINGS=HTTP):
            self.assertIsInstance(get_provider(), HttpEmbeddingProvider)


class FakeProviderTests(TestCase):
    """The guarantees the rest of the test suite builds ranking assertions on."""

    def test_same_text_gives_the_same_vector(self):
        with override_settings(EMBEDDINGS=FAKE):
            first = embed_texts(["Refund policy: two weeks."])
            second = embed_texts(["Refund policy: two weeks."])
        self.assertEqual(first, second)

    def test_vectors_have_the_contract_dimension(self):
        with override_settings(EMBEDDINGS=FAKE):
            vectors = embed_texts(["one", "two words here", ""])
        for vector in vectors:
            self.assertEqual(len(vector), EMBEDDING_DIMENSION)

    def test_shared_words_mean_smaller_distance_than_unrelated(self):
        with override_settings(EMBEDDINGS=FAKE):
            query, hit, unrelated = embed_texts(
                ["refund refund", "refund policy", "zen gardening"]
            )

        def cosine(a, b):
            # Pure-python check; the SQL side is covered by the live probes in the ADR.
            dot = sum(x * y for x, y in zip(a, b))
            norm_a = sum(x * x for x in a) ** 0.5
            norm_b = sum(x * y for x, y in zip(b, b)) ** 0.5
            return dot / (norm_a * norm_b)

        self.assertGreater(cosine(query, hit), cosine(query, unrelated))

    def test_text_without_tokens_still_returns_a_unit_vector(self):
        with override_settings(EMBEDDINGS=FAKE):
            vector = embed_texts(["--"])[0]
        self.assertEqual(vector[0], 1.0)
        self.assertEqual(sum(abs(component) for component in vector[1:]), 0.0)


class EmbedTextsContractTests(TestCase):
    def test_wrong_vector_count_is_rejected(self):
        rogue = mock.Mock(spec=EmbeddingProvider)
        rogue.name = "rogue"
        rogue.embed.return_value = [
            [0.0] * EMBEDDING_DIMENSION
        ] * 3  # two in, three out
        with (
            mock.patch("catalog.embeddings.base.get_provider", return_value=rogue),
            override_settings(EMBEDDINGS=FAKE),
        ):
            with self.assertRaises(RuntimeError):
                embed_texts(["a", "b"])

    def test_wrong_dimension_is_rejected(self):
        rogue = mock.Mock(spec=EmbeddingProvider)
        rogue.name = "rogue"
        rogue.embed.return_value = [[0.1, 0.2]]
        with (
            mock.patch("catalog.embeddings.base.get_provider", return_value=rogue),
            override_settings(EMBEDDINGS=FAKE),
        ):
            with self.assertRaises(RuntimeError):
                embed_texts(["a"])


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class HttpProviderTests(TestCase):
    """The outbound HTTP shape, with requests replaced -- no real call in the suite."""

    def test_missing_configuration_fails_loudly(self):
        for bad in (
            {"PROVIDER": "http", "MODEL": "m", "API_BASE": "", "API_KEY": "k"},
            {"PROVIDER": "http", "MODEL": "m", "API_BASE": "https://x", "API_KEY": ""},
        ):
            with self.subTest(config=bad):
                with self.assertRaises(ImproperlyConfigured):
                    HttpEmbeddingProvider(bad)

    def test_sends_one_batched_request_and_respects_index_order(self):
        provider = HttpEmbeddingProvider(HTTP)
        # Shuffled "index" order: the provider must re-sort before returning.
        payload = {
            "data": [
                {"index": 1, "embedding": [0.2, 0.2]},
                {"index": 0, "embedding": [0.1, 0.1]},
            ]
        }
        with mock.patch("catalog.embeddings.http_api.requests.post") as post:
            post.return_value = _FakeResponse(payload)
            vectors = provider.embed(["first", "second"])

        self.assertEqual(vectors, [[0.1, 0.1], [0.2, 0.2]])
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://embed.local/v1/embeddings")
        self.assertEqual(
            kwargs["json"], {"model": "embed-v1", "input": ["first", "second"]}
        )
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer k")

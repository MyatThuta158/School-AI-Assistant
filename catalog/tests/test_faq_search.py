"""Tests for the hybrid FAQ search (work item 007).

``TransactionTestCase`` is deliberate: the two searches run on their own connections, which
only see committed fixture rows. ``TestCase``'s wrapping transaction would hide them, and the
selector intentionally falls back to sequential execution in that case (production search is
outside a transaction and runs both searches concurrently).

Fixtures use the deterministic fake provider, so no model is downloaded. A vector is set
through the existing embedding service and saved on the row: these tests are about reading,
not about re-embedding.
"""

import threading
import uuid
from unittest import mock

from django.db import connection
from django.test import TransactionTestCase, override_settings

from catalog.models import Course, Faq
from catalog.selectors import faq_search
from catalog.services.embeddings import embed_row

# The test settings already force the fake provider; restated so this module owns its
# determinism even if it is run under different settings.
FAKE = {"PROVIDER": "fake", "MODEL": "x"}


@override_settings(EMBEDDINGS=FAKE)
class FaqHybridSearchTests(TransactionTestCase):
    def setUp(self):
        self.course = Course.objects.create(
            course_name="Mathematics", course_fees=1200, course_type="Core"
        )

    def make_faq(self, question, answer, *, embed=True):
        faq = Faq.objects.create(
            course=self.course, faq_question=question, faq_answer=answer
        )
        if embed:
            embed_row(faq, Faq)
            faq.save(update_fields=["embedding"])
        return faq

    def test_empty_query_returns_empty_list(self):
        self.make_faq("Refund policy?", "Two weeks.")

        self.assertEqual(faq_search.search_faqs("   "), [])

    def test_text_search_finds_a_question_prefix(self):
        faq = self.make_faq("Refund policy?", "Two weeks.", embed=False)

        self.assertEqual(faq_search.search_faqs("refund"), [faq])

    def test_text_search_finds_a_mid_question_match(self):
        faq = self.make_faq("How do I request a refund?", "Two weeks.", embed=False)

        self.assertEqual(faq_search.search_faqs("refund"), [faq])

    def test_vector_search_finds_a_word_only_in_the_answer(self):
        faq = self.make_faq(
            "Can I get my money back?", "Refund within two weeks.", embed=True
        )

        # The question column has no "refund", so only the semantic ranking can find this.
        self.assertEqual(faq_search.search_faqs("refund"), [faq])

    def test_faq_found_by_both_searches_ranks_first(self):
        both = self.make_faq("Refund policy?", "Refund")
        text_only = self.make_faq("Refund request", "Unrelated")
        vector_only = self.make_faq("Money back?", "Refund process")

        results = faq_search.search_faqs("refund")

        self.assertEqual(results[0], both)
        self.assertEqual(set(results), {both, text_only, vector_only})

    def test_provider_failure_falls_back_to_text_results(self):
        faq = self.make_faq("Refund policy?", "Two weeks.", embed=False)

        with (
            mock.patch.object(
                faq_search, "embed_texts", side_effect=RuntimeError("provider down")
            ),
            self.assertLogs("catalog.selectors.faq_search", level="ERROR"),
        ):
            results = faq_search.search_faqs("refund")

        self.assertEqual(results, [faq])

    def test_both_searches_run_in_parallel(self):
        barrier = threading.Barrier(2, timeout=5)

        def wait_for_peer(query, candidates):
            barrier.wait()
            return []

        with (
            mock.patch.object(faq_search, "_text_search", side_effect=wait_for_peer),
            mock.patch.object(faq_search, "_vector_search", side_effect=wait_for_peer),
        ):
            self.assertEqual(faq_search.search_faqs("refund"), [])

    def test_no_rows_at_all_returns_empty_list(self):
        self.assertEqual(faq_search.search_faqs("refund"), [])

    def test_no_text_match_returns_the_vector_ranking(self):
        faq = self.make_faq("Refund policy?", "Two weeks.")

        # An exact cosine top-k always returns the nearest embedded row when one exists:
        # relevance cut-offs belong to the future answer step, not to retrieval.
        self.assertEqual(faq_search.search_faqs("parking"), [faq])

    def test_limit_bounds_the_result(self):
        for number in range(5):
            self.make_faq(f"Refund question {number}", "Two weeks.", embed=False)

        self.assertEqual(len(faq_search.search_faqs("refund", limit=2)), 2)

    def test_repeated_search_is_deterministic(self):
        self.make_faq("Refund policy?", "Two weeks.")
        self.make_faq("Refund request", "Unrelated")

        first = [faq.pk for faq in faq_search.search_faqs("refund")]
        second = [faq.pk for faq in faq_search.search_faqs("refund")]

        self.assertEqual(first, second)

    def test_question_index_exists(self):
        self.assertIn("ix_faq_question", {index.name for index in Faq._meta.indexes})
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM sys.indexes "
                "WHERE [name] = %s AND [object_id] = OBJECT_ID('FAQ')",
                ["ix_faq_question"],
            )
            self.assertEqual(cursor.fetchone()[0], 1)

    def test_unknown_ids_are_not_returned(self):
        """A row deleted between search and load is skipped, not a KeyError."""
        self.make_faq("Refund policy?", "Two weeks.", embed=False)

        with mock.patch.object(faq_search, "_rrf_fuse", return_value=[uuid.uuid4()]):
            self.assertEqual(faq_search.search_faqs("refund"), [])

"""Tests for GET /api/v1/search/ (ticket 03).

All ranking assertions use the deterministic fake provider: no network, no model
download. The rows are backfilled through the service (the same path the management
command uses) so these tests stay about the read path.
"""

from datetime import UTC, datetime, time

from django.test import override_settings

from catalog.models import ClassTimetable, Course, Embedding, Faq
from catalog.selectors import MAX_SEARCH_LIMIT
from catalog.serializers import SemanticSearchQuerySerializer
from catalog.services.embedding_sync import (
    EmbeddingItem,
    course_text,
    faq_text,
    remove_embedding,
    timetable_text,
    upsert_embeddings,
)
from catalog.tests import CatalogAPITestCase

FAKE = {"PROVIDER": "fake", "MODEL": "x", "API_BASE": "", "API_KEY": ""}


@override_settings(EMBEDDINGS=FAKE)
class SemanticSearchTests(CatalogAPITestCase):
    def setUp(self):
        super().setUp()
        self.course.course_description = "Algebra and geometry."
        self.course.save(update_fields=["course_description"])
        self.art = Course.objects.create(
            course_name="Art",
            course_fees=300,
            course_type="Elective",
            course_description="Painting and drawing.",
        )
        self.faq = Faq.objects.create(
            course=self.course, faq_question="Refund policy?", faq_answer="Two weeks."
        )
        self.entry = ClassTimetable.objects.create(
            course=self.course,
            class_timetable_date=datetime(2026, 3, 5, 9, tzinfo=UTC),
            class_timetable_from=time(9),
            class_timetable_to=time(10, 30),
            class_timetable_max_student=30,
        )
        upsert_embeddings(
            [
                EmbeddingItem(
                    Embedding.TYPE_COURSE, self.course.pk, course_text(self.course)
                ),
                EmbeddingItem(
                    Embedding.TYPE_COURSE, self.art.pk, course_text(self.art)
                ),
                EmbeddingItem(Embedding.TYPE_FAQ, self.faq.pk, faq_text(self.faq)),
                EmbeddingItem(
                    Embedding.TYPE_TIMETABLE, self.entry.pk, timetable_text(self.entry)
                ),
            ]
        )

    def _search(self, params):
        return self.client.get("/api/v1/search/", params)

    def test_search_is_public(self):
        response = self._search({"q": "refund"})
        self.assertEqual(response.status_code, 200)

    def test_refund_query_ranks_the_faq_first(self):
        body = self._search({"q": "refund policy"}).json()

        self.assertEqual(body["count"], 4)
        self.assertEqual(body["results"][0]["resource_type"], Embedding.TYPE_FAQ)
        self.assertEqual(body["results"][0]["id"], str(self.faq.pk))
        self.assertEqual(body["results"][0]["title"], "Refund policy?")
        self.assertIsInstance(body["results"][0]["score"], float)

    def test_course_discovery_by_description(self):
        results = self._search({"q": "painting"}).json()["results"]
        self.assertEqual(results[0]["id"], str(self.art.pk))
        self.assertEqual(results[0]["title"], "Art")

    def test_timetable_hit_by_date_phrasing(self):
        results = self._search({"q": "2026 03 05"}).json()["results"]
        self.assertEqual(results[0]["resource_type"], Embedding.TYPE_TIMETABLE)
        self.assertEqual(results[0]["id"], str(self.entry.pk))
        self.assertEqual(results[0]["date"], "2026-03-05")

    def test_results_are_ordered_by_score(self):
        scores = [
            hit["score"] for hit in self._search({"q": "refund"}).json()["results"]
        ]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_type_restricts_results(self):
        body = self._search({"q": "refund", "type": Embedding.TYPE_FAQ}).json()

        self.assertEqual(body["count"], 1)
        self.assertEqual(body["results"][0]["resource_type"], Embedding.TYPE_FAQ)

    def test_limit_bounds_the_result_count(self):
        self.assertEqual(
            len(self._search({"q": "class", "limit": 1}).json()["results"]), 1
        )

    def test_limit_above_the_cap_is_clamped(self):
        serializer = SemanticSearchQuerySerializer(data={"q": "class", "limit": 100})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["limit"], MAX_SEARCH_LIMIT)

    def test_missing_q_is_a_field_keyed_400(self):
        response = self._search({})
        self.assertEqual(response.status_code, 400)
        self.assertIn("q", response.json())

    def test_blank_q_is_a_field_keyed_400(self):
        response = self._search({"q": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertIn("q", response.json())

    def test_unknown_type_is_a_field_keyed_400(self):
        response = self._search({"q": "refund", "type": "teacher"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("type", response.json())

    def test_limit_below_one_is_a_field_keyed_400(self):
        response = self._search({"q": "refund", "limit": 0})
        self.assertEqual(response.status_code, 400)
        self.assertIn("limit", response.json())

    def test_deleted_record_is_not_returned(self):
        faq_id = self.faq.pk
        self.faq.delete()
        remove_embedding(Embedding.TYPE_FAQ, faq_id)

        body = self._search({"q": "refund", "type": Embedding.TYPE_FAQ}).json()
        self.assertEqual(body["count"], 0)
        self.assertEqual(body["results"], [])

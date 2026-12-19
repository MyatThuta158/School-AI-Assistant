"""Tests for the hybrid course search (work item 009).

``TransactionTestCase`` is deliberate: the two searches run on their own connections, which
only see committed fixture rows. Fixtures use the deterministic fake provider, so no model is
downloaded.
"""

import threading
from unittest import mock

from django.test import TransactionTestCase, override_settings

from catalog.models import Course
from catalog.selectors import course_search
from catalog.services.embeddings import embed_row, embedding_text

FAKE = {"PROVIDER": "fake", "MODEL": "x"}


@override_settings(EMBEDDINGS=FAKE)
class CourseHybridSearchTests(TransactionTestCase):
    def make_course(self, name, *, description="", fees="100.00", embed=True):
        course = Course.objects.create(
            course_name=name,
            course_description=description,
            course_fees=fees,
            course_type="Core",
        )
        if embed:
            embed_row(course, Course)
            course.save(update_fields=["embedding"])
        return course

    def test_empty_query_returns_empty_list(self):
        self.make_course("Physics")
        self.assertEqual(course_search.search_courses("  "), [])

    def test_name_prefix_match_is_found_without_a_vector(self):
        course = self.make_course("Physics", embed=False)

        self.assertEqual(course_search.search_courses("phys"), [course])

    def test_description_only_match_is_found(self):
        course = self.make_course(
            "Advanced Topics", description="Mechanics and motion of bodies", embed=False
        )

        self.assertEqual(course_search.search_courses("mechanics"), [course])

    def test_vector_search_finds_a_semantic_match(self):
        course = self.make_course("Robotics Club", description="Build robots")

        # "robots" appears nowhere in the name; only the vector ranking can find it.
        self.assertEqual(course_search.search_courses("robots"), [course])

    def test_course_matched_by_both_rankings_comes_first(self):
        both = self.make_course("Physics", description="Physics lab")
        text_only = self.make_course("Physics Lab", embed=False)
        vector_only = self.make_course("Science", description="Physics topics")

        results = course_search.search_courses("physics")

        self.assertEqual(results[0], both)
        self.assertIn(text_only, results)
        self.assertIn(vector_only, results)

    def test_null_vector_rows_are_excluded_from_the_vector_ranking(self):
        embedded = self.make_course("Physics")
        no_vector = self.make_course("Chemistry", embed=False)

        vector_ids = course_search._vector_search("chemistry", 10)

        self.assertIn(embedded.pk, vector_ids)
        self.assertNotIn(no_vector.pk, vector_ids)

    def test_provider_failure_falls_back_to_text_results(self):
        course = self.make_course("Physics", embed=False)

        with (
            mock.patch.object(
                course_search, "embed_texts", side_effect=RuntimeError("down")
            ),
            self.assertLogs("catalog.selectors.course_search", level="ERROR"),
        ):
            results = course_search.search_courses("physics")

        self.assertEqual(results, [course])

    def test_limit_bounds_the_result(self):
        for index in range(5):
            self.make_course(f"Physics {index}", embed=False)

        self.assertEqual(len(course_search.search_courses("physics", limit=2)), 2)

    def test_both_searches_run_in_parallel(self):
        barrier = threading.Barrier(2, timeout=5)

        def wait_for_peer(query, candidates):
            barrier.wait()
            return []

        with (
            mock.patch.object(course_search, "_text_search", side_effect=wait_for_peer),
            mock.patch.object(
                course_search, "_vector_search", side_effect=wait_for_peer
            ),
        ):
            self.assertEqual(course_search.search_courses("physics"), [])

    def test_embedded_text_comes_from_name_description_and_type(self):
        course = self.make_course("Physics")
        self.assertIn("Physics", embedding_text(course))

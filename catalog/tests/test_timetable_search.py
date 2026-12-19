"""Tests for the hybrid timetable search (work item 009).

``TransactionTestCase`` is deliberate: the two searches run on their own connections, which
only see committed fixture rows.
"""

import threading
from datetime import UTC, datetime
from unittest import mock

from django.test import TransactionTestCase, override_settings

from catalog.models import ClassTimetable, Course
from catalog.selectors import timetable_search
from catalog.services.embeddings import embed_row

FAKE = {"PROVIDER": "fake", "MODEL": "x"}


@override_settings(EMBEDDINGS=FAKE)
class TimetableHybridSearchTests(TransactionTestCase):
    def setUp(self):
        self.maths = Course.objects.create(
            course_name="Mathematics", course_fees=1200, course_type="Core"
        )
        self.art = Course.objects.create(
            course_name="Art", course_fees=300, course_type="Elective"
        )

    def make_entry(self, course, day, start="09:00", end="10:00", *, embed=True):
        entry = ClassTimetable.objects.create(
            course=course,
            class_timetable_date=datetime(2026, 12, day, tzinfo=UTC),
            class_timetable_from=start,
            class_timetable_to=end,
            class_timetable_max_student=10,
        )
        if embed:
            embed_row(entry, ClassTimetable)
            entry.save(update_fields=["embedding"])
        return entry

    def test_empty_query_returns_empty_list(self):
        self.make_entry(self.maths, 14)
        self.assertEqual(timetable_search.search_timetables("  "), [])

    def test_course_name_match_returns_entries_with_course_loaded(self):
        first = self.make_entry(self.maths, 14)
        second = self.make_entry(self.maths, 15)
        self.make_entry(self.art, 16, embed=False)

        results = timetable_search.search_timetables("maths")

        self.assertEqual({entry.pk for entry in results}, {first.pk, second.pk})
        self.assertTrue(
            all(entry.course.course_name == "Mathematics" for entry in results)
        )

    def test_course_name_prefix_is_ordered_chronologically(self):
        later = self.make_entry(self.maths, 20, embed=False)
        earlier = self.make_entry(self.maths, 14, embed=False)

        results = timetable_search.search_timetables("math")

        self.assertEqual([entry.pk for entry in results], [earlier.pk, later.pk])

    def test_vector_search_finds_entries_without_a_name_match(self):
        entry = self.make_entry(self.art, 16, start="15:30", end="17:00")

        # "afternoon" appears in no course name; the embedded date/time/seats are the only
        # signal, so the entry can come back only through the vector ranking.
        self.assertEqual(timetable_search._text_search("afternoon", 10), [])
        self.assertEqual(timetable_search.search_timetables("afternoon"), [entry])

    def test_null_vector_rows_stay_reachable_by_text(self):
        entry = self.make_entry(self.art, 16, embed=False)

        self.assertIn(entry, timetable_search.search_timetables("art"))
        self.assertNotIn(entry.pk, timetable_search._vector_search("art", 10))

    def test_course_matched_by_both_rankings_comes_first(self):
        both = self.make_entry(self.maths, 14)
        text_only = self.make_entry(self.maths, 15, embed=False)

        results = timetable_search.search_timetables("mathematics")

        self.assertEqual(results[0], both)
        self.assertIn(text_only, results)

    def test_provider_failure_falls_back_to_text_results(self):
        entry = self.make_entry(self.maths, 14, embed=False)

        with (
            mock.patch.object(
                timetable_search, "embed_texts", side_effect=RuntimeError("down")
            ),
            self.assertLogs("catalog.selectors.timetable_search", level="ERROR"),
        ):
            results = timetable_search.search_timetables("math")

        self.assertEqual([result.pk for result in results], [entry.pk])

    def test_limit_bounds_the_result(self):
        for day in range(10, 15):
            self.make_entry(self.maths, day, embed=False)

        self.assertEqual(len(timetable_search.search_timetables("math", limit=2)), 2)

    def test_both_searches_run_in_parallel(self):
        barrier = threading.Barrier(2, timeout=5)

        def wait_for_peer(query, candidates):
            barrier.wait()
            return []

        with (
            mock.patch.object(
                timetable_search, "_text_search", side_effect=wait_for_peer
            ),
            mock.patch.object(
                timetable_search, "_vector_search", side_effect=wait_for_peer
            ),
        ):
            self.assertEqual(timetable_search.search_timetables("maths"), [])

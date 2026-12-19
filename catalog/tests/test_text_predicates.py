"""Shared text predicates: CHARINDEX-based prefix/contains instead of LIKE.

The dev database answers LIKE inconsistently (e.g. ``'Mathematics' LIKE 'Maths%'`` -> 0),
so every hybrid search builds its text half from these helpers. ``TransactionTestCase``
because nothing here touches fixtures.
"""

from django.db import transaction
from django.test import TestCase, TransactionTestCase

from catalog.models import Course
from catalog.selectors import text_predicates


class TextPredicateTests(TransactionTestCase):
    def setUp(self):
        self.physics = Course.objects.create(
            course_name="Physics", course_fees=1, course_type="Core"
        )
        self.arts = Course.objects.create(
            course_name="Fine Arts", course_fees=1, course_type="Elective"
        )

    def names(self, queryset):
        return set(queryset.values_list("course_name", flat=True))

    def test_starts_with_matches_a_lowercase_prefix(self):
        result = text_predicates.starts_with(
            Course.objects.all(), "[Course].[course_name]", "phys"
        )
        self.assertEqual(self.names(result), {"Physics"})

    def test_starts_with_ignores_a_mid_string_match(self):
        result = text_predicates.starts_with(
            Course.objects.all(), "[Course].[course_name]", "arts"
        )
        self.assertEqual(self.names(result), set())

    def test_starts_with_treats_wildcards_literally_enough(self):
        result = text_predicates.starts_with(
            Course.objects.all(), "[Course].[course_name]", "%"
        )
        self.assertEqual(self.names(result), set())

    def test_contains_reaches_the_middle_of_the_value(self):
        result = text_predicates.contains(
            Course.objects.all(), "[Course].[course_name]", "arts"
        )
        self.assertEqual(self.names(result), {"Fine Arts"})

    def test_contains_any_needs_one_matching_term(self):
        result = text_predicates.contains_any(
            Course.objects.all(), "[Course].[course_name]", ["zzz", "physic"]
        )
        self.assertEqual(self.names(result), {"Physics"})

    def test_contains_any_without_terms_matches_nothing(self):
        result = text_predicates.contains_any(
            Course.objects.all(), "[Course].[course_name]", []
        )
        self.assertEqual(self.names(result), set())


class TextPredicateTransactionTests(TestCase):
    """The predicates also work inside the caller's transaction (the common case)."""

    def test_prefix_match_inside_an_atomic_block(self):
        Course.objects.create(
            course_name="Chemistry", course_fees=1, course_type="Core"
        )

        with transaction.atomic():
            result = text_predicates.starts_with(
                Course.objects.all(), "[Course].[course_name]", "chem"
            )
            self.assertEqual(
                list(result.values_list("course_name", flat=True)), ["Chemistry"]
            )

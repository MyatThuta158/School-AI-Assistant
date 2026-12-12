"""Tests for the catalog API, one module per resource.

Run with ``python manage.py test catalog``.
"""

from datetime import UTC, datetime, timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from catalog.models import ClassTimetable, Course, Faq


class CatalogAPITestCase(TestCase):
    """Shared fixtures: one course, one staff account, one plain user."""

    def setUp(self):
        self.client = APIClient()
        self.course = Course.objects.create(
            course_name="Mathematics", course_fees=1200, course_type="Core"
        )
        self.staff = User.objects.create_user(
            username="staff", password="x", is_staff=True
        )
        self.student = User.objects.create_user(username="student", password="x")

    @staticmethod
    def slot(day, hour=9):
        return datetime(2026, 3, day, hour, tzinfo=UTC)

    def make_entry(self, course=None, day=5, start="09:00", end="10:00"):
        return ClassTimetable.objects.create(
            course=course or self.course,
            class_timetable_date=self.slot(day),
            class_timetable_from=start,
            class_timetable_to=end,
            class_timetable_max_student=10,
        )


# Named here so the resource modules don't each re-import the fixtures.
__all__ = ["CatalogAPITestCase", "ClassTimetable", "Course", "Faq", "timedelta"]

"""Tests for /api/v1/timetable/."""

import uuid
from unittest import mock

from django.db import IntegrityError
from rest_framework.exceptions import ValidationError

from catalog.api import timetable
from catalog.models import ClassTimetable
from catalog.serializers import ClassTimetableSerializer
from catalog.tests import CatalogAPITestCase


def payload(course, day=2, start="09:00", end="10:00", students=5):
    return {
        "course": str(course.pk),
        "class_timetable_date": f"2026-04-{day:02d}T00:00:00Z",
        "class_timetable_from": start,
        "class_timetable_to": end,
        "class_timetable_max_student": students,
    }


class TimetableListTests(CatalogAPITestCase):
    def setUp(self):
        super().setUp()
        self.make_entry(day=30)
        self.make_entry(day=31)

    def test_list_is_public(self):
        response = self.client.get("/api/v1/timetable/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 2)

    def test_list_query_count_is_constant(self):
        with self.assertNumQueries(2):
            self.client.get("/api/v1/timetable/")
        self.make_entry(day=20)
        self.make_entry(day=21)
        with self.assertNumQueries(2):
            self.client.get("/api/v1/timetable/")


class TimetableCreateTests(CatalogAPITestCase):
    def test_staff_can_create(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/v1/timetable/", payload(self.course), format="json"
        )
        self.assertEqual(response.status_code, 201)

    def test_anonymous_cannot_create(self):
        response = self.client.post(
            "/api/v1/timetable/", payload(self.course), format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_start_must_precede_end(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/v1/timetable/",
            payload(self.course, start="11:00", end="10:00"),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("class_timetable_to", response.json())

    def test_zero_capacity_is_rejected(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/v1/timetable/", payload(self.course, students=0), format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_check_constraint_is_400_with_detail(self):
        """A CHECK constraint must be reported as a 400, never a 500."""
        self.client.force_authenticate(self.staff)
        error = IntegrityError("CHECK constraint 'ck_timetable_capacity_positive' failed")
        with mock.patch(
            "catalog.serializers.class_timetable.ClassTimetableSerializer.save",
            side_effect=error,
        ):
            response = self.client.post(
                "/api/v1/timetable/", payload(self.course), format="json"
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("detail", response.json())

    def test_duplicate_slot_is_rejected(self):
        self.client.force_authenticate(self.staff)
        first = self.client.post("/api/v1/timetable/", payload(self.course), format="json")
        second = self.client.post("/api/v1/timetable/", payload(self.course), format="json")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 400)
        self.assertIn("class_timetable_from", second.json())

    def test_racing_slot_clash_is_400_not_500(self):
        """A pre-save check that passes must not turn a constraint violation into a 500."""
        self.client.force_authenticate(self.staff)
        url = "/api/v1/timetable/"
        original_validate = ClassTimetableSerializer.validate

        def only_the_clash_check_skipped(self, attrs):
            # Behaves like the real validate(), but never notices the existing slot —
            # what two concurrent requests see. The database is the only guard left.
            if (
                attrs.get("class_timetable_from")
                and attrs.get("class_timetable_to")
                and attrs["class_timetable_from"] >= attrs["class_timetable_to"]
            ):
                raise ValidationError({"class_timetable_to": "Must be later than the start time."})
            return attrs

        first = self.client.post(url, payload(self.course), format="json")
        self.assertEqual(first.status_code, 201)

        with mock.patch.object(ClassTimetableSerializer, "validate", only_the_clash_check_skipped):
            second = self.client.post(url, payload(self.course), format="json")
        self.assertEqual(second.status_code, 400)
        self.assertEqual(second.json(), timetable.SLOT_TAKEN)
        self.assertEqual(ClassTimetable.objects.count(), 1)
        self.assertIs(ClassTimetableSerializer.validate, original_validate)


class TimetableDetailTests(CatalogAPITestCase):
    def setUp(self):
        super().setUp()
        self.entry = self.make_entry(day=5)

    def test_retrieve(self):
        response = self.client.get(f"/api/v1/timetable/{self.entry.pk}/")
        self.assertEqual(response.status_code, 200)

    def test_unknown_uuid_is_404(self):
        self.assertEqual(
            self.client.get(f"/api/v1/timetable/{uuid.uuid4()}/").status_code, 404
        )

    def test_patch_end_before_existing_start_is_400(self):
        """validate() must fall back to the stored start when PATCH omits it."""
        self.client.force_authenticate(self.staff)
        response = self.client.patch(
            f"/api/v1/timetable/{self.entry.pk}/",
            {"class_timetable_to": "08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("class_timetable_to", response.json())

    def test_put_replaces(self):
        self.client.force_authenticate(self.staff)
        response = self.client.put(
            f"/api/v1/timetable/{self.entry.pk}/",
            payload(self.course, day=6, start="13:00", end="14:00"),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.class_timetable_from.strftime("%H:%M"), "13:00")

    def test_destroy(self):
        self.client.force_authenticate(self.staff)
        response = self.client.delete(f"/api/v1/timetable/{self.entry.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(ClassTimetable.objects.count(), 0)

"""Tests for the per-row catalog embeddings (work item 006).

The vector is part of the row's own INSERT/UPDATE: ``perform_create`` sets it on the instance
before ``serializer.save()``, so these tests assert the stored vector and, for the "one
database call" requirement, the SQL a write actually issues.
"""

import json
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.db import DatabaseError, connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

from catalog.models import ClassTimetable, Course, Faq
from catalog.serializers import CourseSerializer
from catalog.tests import CatalogAPITestCase

# The test settings already force the fake provider; restated so this module owns its
# determinism even if it is run under different settings.
FAKE = {"PROVIDER": "fake", "MODEL": "x"}

_COLUMNS = {
    Course: ("Course", "course_id"),
    Faq: ("FAQ", "faq_id"),
    ClassTimetable: ("Class_Timetable", "class_timetable_id"),
}


def stored_vector(model, pk):
    """The row's vector as a list of floats, or None when it has not been embedded."""
    table, pk_column = _COLUMNS[model]
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT CONVERT(VARCHAR(MAX), [embedding], 2) "
            f"FROM [{table}] WHERE [{pk_column}] = %s",
            [pk],
        )
        row = cursor.fetchone()
    return json.loads(row[0]) if row and row[0] is not None else None


def course_payload(**overrides):
    payload = {
        "course_name": "Physics",
        "course_description": "Mechanics and motion",
        "course_fees": "900.00",
        "course_type": "Core",
    }
    payload.update(overrides)
    return payload


def statements(queries, verb):
    """Captured statements of one kind, tolerating mssql-django's "SET NOCOUNT OFF; " prefix."""
    return [
        q["sql"]
        for q in queries.captured_queries
        if verb in q["sql"].upper().replace("SET NOCOUNT OFF;", "")
    ]


# One vector for every write in a test, so a re-embed is visible as the stored value changing.
PINNED_VECTOR = [0.5] + [0.0] * 383
REEMBEDDED_VECTOR = [0.25] * 384


def pinned(*vectors):
    """Make the provider return each vector in turn, whatever text it is given.

    Each call answers with one vector per input text, so every call gets a one-element list.
    """
    return mock.patch(
        "catalog.services.embeddings.embed_texts",
        side_effect=[[vector] for vector in vectors],
    )


@override_settings(EMBEDDINGS=FAKE)
class EmbeddingWriteTests(CatalogAPITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.staff)

    def _create_course(self, **overrides):
        with pinned(PINNED_VECTOR):
            response = self.client.post(
                "/api/v1/courses/", course_payload(**overrides), format="json"
            )
        self.assertEqual(response.status_code, 201)
        return Course.objects.get(pk=response.json()["course_id"])

    def test_create_course_stores_its_vector_in_one_statement(self):
        with CaptureQueriesContext(connection) as queries:
            course = self._create_course()

        self.assertEqual(stored_vector(Course, course.pk), PINNED_VECTOR)
        # The vector rides along in the row's own INSERT: no follow-up UPDATE.
        self.assertEqual(len(statements(queries, "INSERT")), 1)
        self.assertEqual(len(statements(queries, "UPDATE")), 0)

    def test_update_of_an_embedded_field_reembeds_in_one_statement(self):
        course = self._create_course()

        with CaptureQueriesContext(connection) as queries, pinned(REEMBEDDED_VECTOR):
            response = self.client.patch(
                f"/api/v1/courses/{course.pk}/",
                {"course_description": "Optics and waves"},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(stored_vector(Course, course.pk), REEMBEDDED_VECTOR)
        # One UPDATE carrying the vector, then nothing else.
        self.assertEqual(len(statements(queries, "UPDATE")), 1)

    def test_update_of_another_field_keeps_the_vector(self):
        course = self._create_course()

        with pinned(REEMBEDDED_VECTOR) as provider:
            response = self.client.patch(
                f"/api/v1/courses/{course.pk}/",
                {"course_fees": "1500.00"},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(stored_vector(Course, course.pk), PINNED_VECTOR)
        # Unchanged text -> the model is not even called.
        self.assertEqual(provider.call_count, 0)

    def test_create_faq_stores_its_vector_and_answer_edits_reembed(self):
        with pinned(PINNED_VECTOR):
            response = self.client.post(
                "/api/v1/faqs/",
                {
                    "course": str(self.course.pk),
                    "faq_question": "Refund policy?",
                    "faq_answer": "Two weeks.",
                },
                format="json",
            )
        self.assertEqual(response.status_code, 201)
        faq = Faq.objects.get(pk=response.json()["faq_id"])
        self.assertEqual(stored_vector(Faq, faq.pk), PINNED_VECTOR)

        with pinned(REEMBEDDED_VECTOR):
            response = self.client.patch(
                f"/api/v1/faqs/{faq.pk}/", {"faq_answer": "Thirty days."}, format="json"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(stored_vector(Faq, faq.pk), REEMBEDDED_VECTOR)

    def test_timetable_capacity_edit_reembeds(self):
        with pinned(PINNED_VECTOR):
            response = self.client.post(
                "/api/v1/timetable/",
                {
                    "course": str(self.course.pk),
                    "class_timetable_date": "2026-04-02T00:00:00Z",
                    "class_timetable_from": "09:00",
                    "class_timetable_to": "10:00",
                    "class_timetable_max_student": 5,
                },
                format="json",
            )
        self.assertEqual(response.status_code, 201)
        entry = ClassTimetable.objects.get(pk=response.json()["class_timetable_id"])
        self.assertEqual(stored_vector(ClassTimetable, entry.pk), PINNED_VECTOR)

        with pinned(REEMBEDDED_VECTOR):
            response = self.client.patch(
                f"/api/v1/timetable/{entry.pk}/",
                {"class_timetable_max_student": 30},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(stored_vector(ClassTimetable, entry.pk), REEMBEDDED_VECTOR)

    def test_model_failure_is_503_and_saves_nothing(self):
        # The vector is built before the row is saved, so an unavailable model means the row
        # is never created (no half-written record, nothing for a repair command to fix).
        with (
            mock.patch(
                "catalog.services.embeddings.embed_texts",
                side_effect=RuntimeError("embedding model down"),
            ),
            self.assertLogs("catalog.services.embeddings", level="ERROR"),
        ):
            response = self.client.post(
                "/api/v1/courses/", course_payload(), format="json"
            )

        self.assertEqual(response.status_code, 503)
        self.assertFalse(Course.objects.filter(course_name="Physics").exists())

    def test_database_error_is_logged_and_reported(self):
        # The viewset's guard: an unexpected database failure is logged and returned as a
        # 500 with a readable message instead of leaking the SQL Server error text.
        with (
            mock.patch.object(
                CourseSerializer, "save", side_effect=DatabaseError("connection lost")
            ),
            self.assertLogs("catalog.api.courses", level="ERROR"),
        ):
            response = self.client.post(
                "/api/v1/courses/", course_payload(), format="json"
            )

        self.assertEqual(response.status_code, 500)
        self.assertIn("could not be saved", response.json()["detail"])


@override_settings(EMBEDDINGS=FAKE)
class RefreshEmbeddingsCommandTests(CatalogAPITestCase):
    def setUp(self):
        super().setUp()
        self.faq = Faq.objects.create(
            course=self.course, faq_question="Refund policy?", faq_answer="Two weeks."
        )
        self.entry = self.make_entry()

    def _run(self, *args):
        out = StringIO()
        call_command("refresh_embeddings", *args, stdout=out)
        return out.getvalue()

    def test_backfills_rows_created_without_a_vector(self):
        # Rows created straight through the ORM (admin, shell, bulk_load) carry no vector.
        self.assertIsNone(stored_vector(Course, self.course.pk))

        output = self._run()

        for model, pk in (
            (Course, self.course.pk),
            (Faq, self.faq.pk),
            (ClassTimetable, self.entry.pk),
        ):
            self.assertEqual(len(stored_vector(model, pk)), 384)
        self.assertIn("Embedded 3 row(s)", output)

    def test_rows_written_through_the_api_need_no_backfill(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post("/api/v1/courses/", course_payload(), format="json")
        self.assertEqual(response.status_code, 201)
        created = Course.objects.get(pk=response.json()["course_id"])
        self.assertEqual(len(stored_vector(Course, created.pk)), 384)

        # Only the three fixture rows are still missing a vector.
        self.assertIn("Embedded 3 row(s)", self._run())

    def test_second_run_writes_nothing(self):
        self._run()

        self.assertIn("nothing was written", self._run())

    def test_type_restricts_the_run(self):
        output = self._run("--type", "faq")

        self.assertIn("faq", output)
        self.assertIsNone(stored_vector(Course, self.course.pk))
        self.assertEqual(len(stored_vector(Faq, self.faq.pk)), 384)

    def test_force_rewrites_every_row(self):
        self._run()

        self.assertIn("Embedded 3 row(s)", self._run("--force"))

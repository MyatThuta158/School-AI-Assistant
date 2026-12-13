"""Tests for the per-row catalog embeddings (work item 006).

The vector write is scheduled with ``transaction.on_commit``, so every API call here runs
inside ``captureOnCommitCallbacks(execute=True)``: a TestCase's outer transaction never
commits, and the hook would otherwise never fire. Assertions are about the stored vector,
never about calls into the service.
"""

import json
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.db import connection
from django.test import override_settings

from catalog.models import ClassTimetable, Course, Faq
from catalog.tests import CatalogAPITestCase

# The test settings already force the fake provider; restated so this module owns its
# determinism even if it is run under different settings.
FAKE = {"PROVIDER": "fake", "MODEL": "x"}

# The vector column is not a model field, so the only way to observe it is SQL.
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
            f"SELECT CAST([embedding] AS NVARCHAR(MAX)) FROM [{table}] WHERE [{pk_column}] = %s",
            [pk],
        )
        row = cursor.fetchone()
    return json.loads(row[0]) if row and row[0] is not None else None


@override_settings(EMBEDDINGS=FAKE)
class EmbeddingWriteTests(CatalogAPITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.staff)

    def _call(self, method, url, data):
        """One API write, with the on_commit embedding hook executed."""
        with self.captureOnCommitCallbacks(execute=True):
            return getattr(self.client, method)(url, data, format="json")

    def _create_course(self, **overrides):
        payload = {
            "course_name": "Physics",
            "course_description": "Mechanics and motion",
            "course_fees": "900.00",
            "course_type": "Core",
        }
        payload.update(overrides)
        response = self._call("post", "/api/v1/courses/", payload)
        self.assertEqual(response.status_code, 201)
        return Course.objects.get(pk=response.json()["course_id"])

    def test_create_course_stores_its_vector(self):
        course = self._create_course()

        vector = stored_vector(Course, course.pk)
        self.assertIsNotNone(vector)
        self.assertEqual(len(vector), 384)

    def test_update_of_an_embedded_field_reembeds(self):
        course = self._create_course()
        before = stored_vector(Course, course.pk)

        response = self._call(
            "patch",
            f"/api/v1/courses/{course.pk}/",
            {"course_description": "Optics and waves"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(stored_vector(Course, course.pk), before)

    def test_update_of_another_field_keeps_the_vector(self):
        course = self._create_course()
        before = stored_vector(Course, course.pk)

        response = self._call(
            "patch", f"/api/v1/courses/{course.pk}/", {"course_fees": "1500.00"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(stored_vector(Course, course.pk), before)

    def test_create_faq_stores_its_vector_and_answer_edits_reembed(self):
        response = self._call(
            "post",
            "/api/v1/faqs/",
            {
                "course": str(self.course.pk),
                "faq_question": "Refund policy?",
                "faq_answer": "Two weeks.",
            },
        )
        self.assertEqual(response.status_code, 201)
        faq = Faq.objects.get(pk=response.json()["faq_id"])
        before = stored_vector(Faq, faq.pk)
        self.assertEqual(len(before), 384)

        response = self._call(
            "patch", f"/api/v1/faqs/{faq.pk}/", {"faq_answer": "Thirty days."}
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(stored_vector(Faq, faq.pk), before)

    def test_timetable_capacity_edit_reembeds(self):
        response = self._call(
            "post",
            "/api/v1/timetable/",
            {
                "course": str(self.course.pk),
                "class_timetable_date": "2026-04-02T00:00:00Z",
                "class_timetable_from": "09:00",
                "class_timetable_to": "10:00",
                "class_timetable_max_student": 5,
            },
        )
        self.assertEqual(response.status_code, 201)
        entry = ClassTimetable.objects.get(pk=response.json()["class_timetable_id"])
        before = stored_vector(ClassTimetable, entry.pk)
        self.assertEqual(len(before), 384)

        response = self._call(
            "patch",
            f"/api/v1/timetable/{entry.pk}/",
            {"class_timetable_max_student": 30},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(stored_vector(ClassTimetable, entry.pk), before)

    def test_provider_failure_keeps_the_row_and_logs(self):
        with (
            mock.patch(
                "catalog.services.embeddings.embed_texts",
                side_effect=RuntimeError("embedding model down"),
            ),
            self.assertLogs("catalog.services.embeddings", level="ERROR") as logs,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                "/api/v1/courses/",
                {
                    "course_name": "Physics",
                    "course_description": "Mechanics and motion",
                    "course_fees": "900.00",
                    "course_type": "Core",
                },
                format="json",
            )

        self.assertEqual(response.status_code, 201)
        course = Course.objects.get(pk=response.json()["course_id"])
        self.assertIsNone(stored_vector(Course, course.pk))
        self.assertIn("refresh_embeddings", "\n".join(logs.output))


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

    def test_backfills_rows_created_outside_the_api(self):
        output = self._run()

        for model, pk in (
            (Course, self.course.pk),
            (Faq, self.faq.pk),
            (ClassTimetable, self.entry.pk),
        ):
            self.assertEqual(len(stored_vector(model, pk)), 384)
        self.assertIn("Embedded 3 row(s)", output)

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

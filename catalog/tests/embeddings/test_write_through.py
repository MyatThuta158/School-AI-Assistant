"""Ticket 02: catalog CRUD keeps the Embedding table in step (write-through sync).

The sync work is scheduled with ``transaction.on_commit``, so every API call here runs
inside ``captureOnCommitCallbacks(execute=True)``: in a TestCase the outer transaction
never commits, and the hook would otherwise wait forever. Every assertion is about the
observable result (a row exists/refreshed/removed), not about calls into the service.
"""

import hashlib
from unittest import mock

from django.test import override_settings

from catalog.models import ClassTimetable, Course, Embedding, Faq
from catalog.services.embedding_sync import (
    course_text,
    faq_text,
    timetable_text,
    upsert_embedding,
)
from catalog.tests import CatalogAPITestCase

FAKE = {"PROVIDER": "fake", "MODEL": "x", "API_BASE": "", "API_KEY": ""}


@override_settings(EMBEDDINGS=FAKE)
class WriteThroughTests(CatalogAPITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.staff)

    def _call(self, method, url, data=None):
        """Run one API write and execute the on_commit embedding hook it scheduled."""
        with self.captureOnCommitCallbacks(execute=True):
            return getattr(self.client, method)(url, data, format="json")

    def _embedding(self, resource_type, resource_id):
        return Embedding.objects.get(
            resource_type=resource_type, resource_id=resource_id
        )

    def _hash(self, text):
        return hashlib.sha256(text.encode()).hexdigest()

    def test_create_course_writes_its_embedding(self):
        response = self._call(
            "post",
            "/api/v1/courses/",
            {"course_name": "Physics", "course_type": "Core", "course_fees": "900.00"},
        )

        self.assertEqual(response.status_code, 201)
        course = Course.objects.get(pk=response.json()["course_id"])
        row = self._embedding(Embedding.TYPE_COURSE, course.pk)
        self.assertEqual(row.content_hash, self._hash(course_text(course)))

    def test_update_course_refreshes_the_course_and_its_children(self):
        faq = Faq.objects.create(
            course=self.course, faq_question="Refund policy?", faq_answer="Two weeks."
        )
        upsert_embedding(Embedding.TYPE_FAQ, faq.pk, faq_text(faq))

        response = self._call(
            "patch",
            f"/api/v1/courses/{self.course.pk}/",
            {"course_name": "Advanced Mathematics"},
        )

        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        course_row = self._embedding(Embedding.TYPE_COURSE, self.course.pk)
        self.assertEqual(course_row.content_hash, self._hash(course_text(self.course)))
        # The course name is part of the FAQ recipe, so renaming the course must
        # re-embed children that still contain the old name.
        faq_row = self._embedding(Embedding.TYPE_FAQ, faq.pk)
        self.assertEqual(faq_row.content_hash, self._hash(faq_text(faq)))

    def test_unchanged_faq_content_is_not_re_written(self):
        faq = Faq.objects.create(
            course=self.course, faq_question="Refund policy?", faq_answer="Two weeks."
        )
        upsert_embedding(Embedding.TYPE_FAQ, faq.pk, faq_text(faq))
        pk_before = self._embedding(Embedding.TYPE_FAQ, faq.pk).pk

        response = self._call(
            "patch", f"/api/v1/faqs/{faq.pk}/", {"faq_answer": "Two weeks."}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._embedding(Embedding.TYPE_FAQ, faq.pk).pk, pk_before)

    def test_create_faq_writes_its_embedding(self):
        response = self._call(
            "post",
            "/api/v1/faqs/",
            {
                "course": str(self.course.pk),
                "faq_question": "Is there a lab?",
                "faq_answer": "Yes, on Fridays.",
            },
        )

        self.assertEqual(response.status_code, 201)
        faq = Faq.objects.get(pk=response.json()["faq_id"])
        row = self._embedding(Embedding.TYPE_FAQ, faq.pk)
        self.assertEqual(row.content_hash, self._hash(faq_text(faq)))

    def test_create_timetable_writes_its_embedding(self):
        response = self._call(
            "post",
            "/api/v1/timetable/",
            {
                "course": str(self.course.pk),
                "class_timetable_date": "2026-03-05T09:00:00Z",
                "class_timetable_from": "09:00",
                "class_timetable_to": "10:30",
                "class_timetable_max_student": 30,
            },
        )

        self.assertEqual(response.status_code, 201)
        entry = ClassTimetable.objects.get(pk=response.json()["class_timetable_id"])
        row = self._embedding(Embedding.TYPE_TIMETABLE, entry.pk)
        self.assertEqual(row.content_hash, self._hash(timetable_text(entry)))

    def test_delete_faq_removes_its_embedding(self):
        faq = Faq.objects.create(
            course=self.course, faq_question="Refund policy?", faq_answer="Two weeks."
        )
        upsert_embedding(Embedding.TYPE_FAQ, faq.pk, faq_text(faq))

        response = self._call("delete", f"/api/v1/faqs/{faq.pk}/")

        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            Embedding.objects.filter(
                resource_type=Embedding.TYPE_FAQ, resource_id=faq.pk
            ).exists()
        )

    def test_delete_course_removes_its_and_its_childrens_embeddings(self):
        faq = Faq.objects.create(
            course=self.course, faq_question="Refund policy?", faq_answer="Two weeks."
        )
        entry = self.make_entry()
        entry.refresh_from_db()  # the fixture passes "09:00" strings; the recipe needs times
        upsert_embedding(
            Embedding.TYPE_COURSE, self.course.pk, course_text(self.course)
        )
        upsert_embedding(Embedding.TYPE_FAQ, faq.pk, faq_text(faq))
        upsert_embedding(Embedding.TYPE_TIMETABLE, entry.pk, timetable_text(entry))
        self.assertEqual(Embedding.objects.count(), 3)

        response = self._call("delete", f"/api/v1/courses/{self.course.pk}/")

        self.assertEqual(response.status_code, 204)
        # The database cascaded the FAQ/timetable rows; their vectors must go too.
        self.assertEqual(Faq.objects.count(), 0)
        self.assertEqual(ClassTimetable.objects.count(), 0)
        self.assertEqual(Embedding.objects.count(), 0)

    def test_provider_failure_leaves_the_row_committed_and_heals_later(self):
        with (
            mock.patch(
                "catalog.services.embedding_sync.embed_texts",
                side_effect=RuntimeError("embedding provider down"),
            ),
            self.assertLogs("catalog.services.embedding_sync", level="ERROR") as logs,
        ):
            response = self._call(
                "post",
                "/api/v1/courses/",
                {
                    "course_name": "Physics",
                    "course_type": "Core",
                    "course_fees": "900.00",
                },
            )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(Course.objects.filter(course_name="Physics").exists())
        self.assertEqual(Embedding.objects.count(), 0)
        self.assertIn("refresh_embeddings", "\n".join(logs.output))

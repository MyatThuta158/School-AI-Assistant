"""Service seam: upsert/remove keep the Embedding table in step with catalog rows.

These exercise catalog.services.embedding_sync directly (the management command and the
CRUD hooks both call exactly these functions); the hooks' own behaviour is covered by
catalog/tests/embeddings/test_write_through.py.
"""

import hashlib
from datetime import UTC, datetime, time

from django.db import connection
from django.test import TestCase, override_settings

from catalog.models import ClassTimetable, Course, Embedding, Faq
from catalog.services.embedding_sync import (
    course_text,
    faq_text,
    remove_embedding,
    timetable_text,
    upsert_embedding,
)

FAKE = {"PROVIDER": "fake", "MODEL": "x", "API_BASE": "", "API_KEY": ""}
SLOT = datetime(2026, 3, 5, 9, tzinfo=UTC)


@override_settings(EMBEDDINGS=FAKE)
class SyncServiceTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(
            course_name="Mathematics",
            course_fees=1200,
            course_type="Core",
            course_description="Algebra and geometry.",
        )
        self.faq = Faq.objects.create(
            course=self.course, faq_question="Refund policy?", faq_answer="Two weeks."
        )
        self.entry = ClassTimetable.objects.create(
            course=self.course,
            class_timetable_date=SLOT,
            class_timetable_from=time(9),
            class_timetable_to=time(10, 30),
            class_timetable_max_student=30,
        )

    def test_course_text_contains_the_searchable_fields(self):
        text = course_text(self.course)
        # Every phrase a user might describe a course with.
        for needle in ("Mathematics", "Core.", "1200", "Algebra and geometry."):
            self.assertIn(needle, text)

    def test_faq_text_embeds_the_answer_too(self):
        text = faq_text(self.faq)
        self.assertIn("Mathematics", text)
        self.assertIn("Refund policy?", text)
        self.assertIn("Two weeks.", text)  # answer-only words must still match queries

    def test_timetable_text_reads_like_a_sentence(self):
        text = timetable_text(self.entry)
        for needle in ("Mathematics", "2026-03-05", "09:00", "10:30", "30 seats"):
            self.assertIn(needle, text)

    def test_upsert_then_removal_round_trip(self):
        self.assertEqual(Embedding.objects.count(), 0)
        upsert_embedding(
            Embedding.TYPE_COURSE, self.course.pk, course_text(self.course)
        )

        row = Embedding.objects.get(
            resource_type=Embedding.TYPE_COURSE, resource_id=self.course.pk
        )
        self.assertEqual(
            row.content_hash,
            hashlib.sha256(course_text(self.course).encode()).hexdigest(),
        )

        self.assertTrue(remove_embedding(Embedding.TYPE_COURSE, self.course.pk))
        self.assertFalse(
            remove_embedding(Embedding.TYPE_COURSE, self.course.pk)
        )  # second time: nothing
        self.assertEqual(Embedding.objects.count(), 0)

    def test_unchanged_text_is_not_re_written(self):
        upsert_embedding(
            Embedding.TYPE_COURSE, self.course.pk, course_text(self.course)
        )
        row = Embedding.objects.get(resource_type=Embedding.TYPE_COURSE)
        refreshed_before, pk_before = row.refreshed_at, row.pk

        self.assertFalse(
            upsert_embedding(
                Embedding.TYPE_COURSE, self.course.pk, course_text(self.course)
            )
        )

        row.refresh_from_db()
        self.assertEqual((row.refreshed_at, row.pk), (refreshed_before, pk_before))

    def test_all_three_resource_types_can_be_embedded(self):
        for resource_type, text in (
            (Embedding.TYPE_COURSE, course_text(self.course)),
            (Embedding.TYPE_FAQ, faq_text(self.faq)),
            (Embedding.TYPE_TIMETABLE, timetable_text(self.entry)),
        ):
            self.assertTrue(
                upsert_embedding(resource_type, self._pk(resource_type), text)
            )
        self.assertEqual(Embedding.objects.count(), 3)

    def test_changed_text_replaces_the_row(self):
        upsert_embedding(
            Embedding.TYPE_COURSE, self.course.pk, course_text(self.course)
        )
        self.course.course_name = "Advanced Mathematics"
        self.assertTrue(
            upsert_embedding(
                Embedding.TYPE_COURSE, self.course.pk, course_text(self.course)
            )
        )
        # One row, not two: the upsert replaced, not appended.
        self.assertEqual(Embedding.objects.count(), 1)
        row = Embedding.objects.get(resource_type=Embedding.TYPE_COURSE)
        self.assertEqual(
            row.content_hash,
            hashlib.sha256(course_text(self.course).encode()).hexdigest(),
        )

    def test_force_re_embeds_unchanged_content(self):
        upsert_embedding(
            Embedding.TYPE_COURSE, self.course.pk, course_text(self.course)
        )
        pk_before = Embedding.objects.get().pk
        self.assertTrue(
            upsert_embedding(
                Embedding.TYPE_COURSE,
                self.course.pk,
                course_text(self.course),
                force=True,
            )
        )
        self.assertNotEqual(
            Embedding.objects.get().pk, pk_before
        )  # delete + insert happened

    def test_upsert_writes_a_vector_the_database_accepts(self):
        # End-to-end through the real DATABASES engine: the CAST(CAST(? AS NVARCHAR(MAX))
        # AS VECTOR(384)) binding is exercised on the true SQL Server, not a mock.
        upsert_embedding(
            Embedding.TYPE_COURSE, self.course.pk, course_text(self.course)
        )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT TOP (1) VECTOR_DISTANCE('cosine', [embedding], [embedding]) "
                "FROM [Embedding] WHERE [resource_id] = %s",
                [self.course.pk],
            )
            row = cursor.fetchone()
        self.assertIsNotNone(row)
        self.assertAlmostEqual(row[0], 0.0, places=6)

    def _pk(self, resource_type):
        return {
            Embedding.TYPE_COURSE: self.course.pk,
            Embedding.TYPE_FAQ: self.faq.pk,
            Embedding.TYPE_TIMETABLE: self.entry.pk,
        }[resource_type]

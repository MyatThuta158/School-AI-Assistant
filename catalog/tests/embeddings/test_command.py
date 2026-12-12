"""Tests for the refresh_embeddings management command (ticket 01).

The command is the heal/backfill path for rows written outside the API (admin, shell,
bulk load) and for provider outages. It must be idempotent: a second run with unchanged
content writes nothing, and --force is the only way to re-embed anyway.
"""

import hashlib
import io
from datetime import UTC, datetime, time
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase, override_settings

from catalog.models import ClassTimetable, Course, Embedding, Faq
from catalog.services.embedding_sync import course_text, faq_text, timetable_text

FAKE = {"PROVIDER": "fake", "MODEL": "x", "API_BASE": "", "API_KEY": ""}


@override_settings(EMBEDDINGS=FAKE)
class RefreshEmbeddingsCommandTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(
            course_name="Mathematics",
            course_fees=Decimal("1200.00"),
            course_type="Core",
            course_description="Algebra and geometry.",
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

    def _run(self, *args):
        out = io.StringIO()
        call_command("refresh_embeddings", *args, stdout=out)
        return out.getvalue()

    def test_backfills_every_resource_type_written_outside_the_api(self):
        self.assertEqual(Embedding.objects.count(), 0)

        self._run()

        self.assertEqual(Embedding.objects.count(), 3)
        expected = {
            (Embedding.TYPE_COURSE, self.course.pk): course_text(self.course),
            (Embedding.TYPE_FAQ, self.faq.pk): faq_text(self.faq),
            (Embedding.TYPE_TIMETABLE, self.entry.pk): timetable_text(self.entry),
        }
        for key, text in expected.items():
            row = Embedding.objects.get(resource_type=key[0], resource_id=key[1])
            self.assertEqual(
                row.content_hash, hashlib.sha256(text.encode()).hexdigest()
            )

    def test_second_run_is_a_no_op(self):
        self._run()
        pk_before = Embedding.objects.get(resource_type=Embedding.TYPE_COURSE).pk

        output = self._run()

        self.assertIn("already up to date", output)
        self.assertEqual(
            Embedding.objects.get(resource_type=Embedding.TYPE_COURSE).pk, pk_before
        )

    def test_type_restricts_the_backfill(self):
        self._run("--type", "faq")

        self.assertEqual(Embedding.objects.count(), 1)
        self.assertTrue(
            Embedding.objects.filter(
                resource_type=Embedding.TYPE_FAQ, resource_id=self.faq.pk
            ).exists()
        )

    def test_force_re_embeds_unchanged_rows(self):
        self._run()
        pk_before = Embedding.objects.get(resource_type=Embedding.TYPE_COURSE).pk

        output = self._run("--force")

        self.assertIn("Embedded 3 row(s)", output)
        self.assertNotEqual(
            Embedding.objects.get(resource_type=Embedding.TYPE_COURSE).pk, pk_before
        )

"""Backfill or repair the Embedding table: the heal path for the vector index.

Run it after bulk edits made outside the API (admin, shell, bulk_load), on first
deploy of work item 005, and after an embedding-model change (see
docs/adr/002-vector-storage.md for the procedure when the model's dimension changes).

    python manage.py refresh_embeddings              # all resource types
    python manage.py refresh_embeddings --type faq   # one resource type
    python manage.py refresh_embeddings --force      # re-embed even unchanged rows

Unchanged rows are skipped via their content hash, so re-running the command with no
changes (and no --force) writes nothing: it is safe to run as often as you like.
"""

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from catalog.models import ClassTimetable, Course, Embedding, Faq
from catalog.services.embedding_sync import (
    EmbeddingItem,
    course_text,
    faq_text,
    timetable_text,
    upsert_embeddings,
)

# resource type -> (queryset supplier, text recipe). Each queryset joins what its
# recipe reads (course name), so no recipe triggers an extra query per row.
_TYPES = {
    Embedding.TYPE_COURSE: (lambda: Course.objects.order_by("pk"), course_text),
    Embedding.TYPE_FAQ: (
        lambda: Faq.objects.select_related("course").order_by("pk"),
        faq_text,
    ),
    Embedding.TYPE_TIMETABLE: (
        lambda: ClassTimetable.objects.select_related("course").order_by("pk"),
        timetable_text,
    ),
}

_BATCH_SIZE = 200


class Command(BaseCommand):
    help = (
        "Backfill or repair Embedding rows for Course, FAQ and Class_Timetable records."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--type",
            choices=sorted(_TYPES),
            help="Restrict the run to one resource type (default: all three).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Re-embed rows whose content hash is unchanged too "
            "(otherwise unchanged rows are skipped).",
        )

    def handle(self, *args, **options):
        types = [options["type"]] if options["type"] else list(_TYPES)
        force = options["force"]

        written = 0
        for resource_type in types:
            queryset_supplier, build_text = _TYPES[resource_type]
            for batch in self._batches(resource_type, queryset_supplier(), build_text):
                written += upsert_embeddings(batch, force=force)

        if written:
            message = f"Embedded {written} row(s) across {', '.join(types)}."
        else:
            message = "Embeddings are already up to date; nothing was written."
        self.stdout.write(self.style.SUCCESS(message))

    def _batches(self, resource_type, queryset, build_text):
        """Yield EmbeddingItem batches so the provider call (the slow part) stays bounded."""
        batch = []
        for row in queryset.iterator(chunk_size=_BATCH_SIZE):
            batch.append(EmbeddingItem(resource_type, row.pk, build_text(row)))
            if len(batch) == _BATCH_SIZE:
                yield batch
                batch = []
                # Embedding a batch takes a while; drop a connection past its lifetime.
                close_old_connections()
        if batch:
            yield batch

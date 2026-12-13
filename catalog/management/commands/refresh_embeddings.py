"""Embed catalog rows that have no vector yet: the heal path for the catalog columns.

Run it after bulk edits made outside the API (admin, shell, bulk_load), on first deploy of
work item 006, and after an embedding-model change (see
docs/adr/003-embeddings-per-catalog-row.md for the dimension-change procedure).

    python manage.py refresh_embeddings              # rows whose vector is NULL
    python manage.py refresh_embeddings --type faq   # one resource type
    python manage.py refresh_embeddings --force      # re-embed every row

Only rows with a NULL vector are touched by default, so re-running with no changes writes
nothing and is safe to run as often as you like.
"""

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from catalog.embeddings import embed_texts
from catalog.models import ClassTimetable, Course, Faq
from catalog.services.embeddings import (
    embedding_text,
    missing_embedding_ids,
    write_vectors,
)

_BATCH_SIZE = 200

# Resource type -> model. The order is the one used in output and --type choices.
_MODELS = {
    "course": Course,
    "faq": Faq,
    "timetable": ClassTimetable,
}


class Command(BaseCommand):
    help = "Embed catalog rows that have no vector yet (or every row with --force)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--type",
            choices=sorted(_MODELS),
            help="Restrict the run to one resource type (default: all three).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Re-embed every row, not just the rows whose vector is NULL.",
        )

    def handle(self, *args, **options):
        types = [options["type"]] if options["type"] else list(_MODELS)
        force = options["force"]

        written = 0
        for resource_type in types:
            model = _MODELS[resource_type]
            for batch in self._batches(model, force=force):
                vectors = embed_texts([embedding_text(model, row) for row in batch])
                written += write_vectors(
                    model,
                    [
                        (row.pk, vector)
                        for row, vector in zip(batch, vectors, strict=True)
                    ],
                )

        if written:
            message = f"Embedded {written} row(s) across {', '.join(types)}."
        else:
            message = "Every row already has a vector; nothing was written."
        self.stdout.write(self.style.SUCCESS(message))

    def _batches(self, model, *, force: bool):
        """Yield lists of rows to embed, so the provider call (the slow part) stays bounded."""
        batch = []
        for row in self._rows(model, force=force):
            batch.append(row)
            if len(batch) == _BATCH_SIZE:
                yield batch
                batch = []
                # Embedding a batch takes a while; drop a connection past its lifetime.
                close_old_connections()
        if batch:
            yield batch

    def _rows(self, model, *, force: bool):
        if force:
            yield from model.objects.order_by("pk").iterator(chunk_size=_BATCH_SIZE)
            return

        # Only the rows with a NULL vector: fetch their ids, then the rows in chunks small
        # enough for one parameterised `pk__in` (SQL Server caps a statement at 2100 params).
        missing = missing_embedding_ids(model)
        for start in range(0, len(missing), _BATCH_SIZE):
            chunk = missing[start : start + _BATCH_SIZE]
            yield from model.objects.filter(pk__in=chunk).order_by("pk")

"""Embed catalog rows that have no vector yet: the heal path for the catalog columns.

The API builds a row's vector before saving it, so a row written through ``/api/v1/`` is
already embedded. This command exists for rows written around the API (admin, shell,
``bulk_load``) and for re-embedding after a model change (see
``docs/adr/004-embedding-in-the-row-write.md`` for the dimension-change procedure).

    python manage.py refresh_embeddings              # rows whose vector is NULL
    python manage.py refresh_embeddings --type faq   # one resource type
    python manage.py refresh_embeddings --force      # re-embed every row

Only rows with a NULL vector are touched by default, so re-running with no changes writes
nothing and is safe to run as often as you like.
"""

import logging

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, close_old_connections, transaction

from catalog.models import ClassTimetable, Course, Faq
from catalog.services.embeddings import EmbeddingUnavailable, embed_rows

logger = logging.getLogger(__name__)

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
            try:
                for batch in self._batches(model, force=force):
                    written += self._embed_batch(batch, force=force)
            except EmbeddingUnavailable as exc:
                # EmbeddingUnavailable carries an API-friendly message; a command needs the
                # plain one, and must exit non-zero so a deploy script notices.
                raise CommandError(
                    f"Embedding failed for {resource_type} after {written} row(s) were "
                    "written; the rows already updated keep their new vectors, the rest are "
                    "unchanged. Fix the embedding model and re-run."
                ) from exc
            except DatabaseError as exc:
                logger.exception("Writing %s vectors failed.", resource_type)
                raise CommandError(
                    f"Writing {resource_type} vectors failed after {written} row(s): {exc}"
                ) from exc

        if written:
            message = f"Embedded {written} row(s) across {', '.join(types)}."
        else:
            message = "Every row already has a vector; nothing was written."
        self.stdout.write(self.style.SUCCESS(message))

    def _embed_batch(self, batch, *, force: bool) -> int:
        """Embed one batch and save the vectors in one transaction; returns the row count."""
        rows = [row for row in batch if force or row.embedding is None]
        if not rows:
            return 0
        embed_rows(rows)
        # One UPDATE per row on purpose: `bulk_update` builds a single CASE expression whose
        # parameters mssql-django binds as typed nvarchar, which the VECTOR column rejects
        # ("JSON text is not properly formatted"). Per-row saves go through the field's own
        # placeholder instead.
        with transaction.atomic():
            for row in rows:
                row.save(update_fields=["embedding"])
        return len(rows)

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

        # The ORM can filter on the column now: one index-less scan per table, which is
        # cheaper than the two round-trips (ids, then rows) the raw-SQL version needed.
        yield from (
            model.objects.filter(embedding__isnull=True)
            .order_by("pk")
            .iterator(chunk_size=_BATCH_SIZE)
        )

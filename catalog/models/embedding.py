"""One embedding row per embedded catalog record: the AI-assistant retrieval index.

The vector itself lives in the table's ``[embedding] VECTOR(384)`` column, which is
NOT a field on this model: mssql-django has no VectorField, so the column is added by
``catalog/migrations/0004_embedding.py`` with raw ``ALTER TABLE`` SQL and every vector
read/write passes through parameterised SQL in ``catalog.services.embedding_sync``
(writes) and ``catalog.selectors.vector_search`` (reads). The ORM still owns this
table's schema, so ``makemigrations --check`` keeps guarding drift.

Only these three resource types are embedded; the (type, id) pair is unique so sync
writes are idempotent upserts.
"""

import uuid

from django.db import models


class Embedding(models.Model):
    TYPE_COURSE = "course"
    TYPE_FAQ = "faq"
    TYPE_TIMETABLE = "timetable"
    RESOURCE_TYPES = (TYPE_COURSE, TYPE_FAQ, TYPE_TIMETABLE)

    embedding_id = models.UUIDField(
        primary_key=True, default=uuid.uuid7, editable=False
    )
    resource_type = models.CharField(
        max_length=20, choices=[(value, value) for value in RESOURCE_TYPES]
    )
    resource_id = models.UUIDField()
    # sha256 hex of the embedded text; lets the sync skip re-embedding unchanged content.
    content_hash = models.CharField(max_length=64)
    # Set explicitly on every write (rows are inserted with raw SQL, so auto_now never fires).
    refreshed_at = models.DateTimeField()

    class Meta:
        db_table = "Embedding"
        constraints = [
            # One vector per catalog row: sync deletes then re-inserts against this.
            models.UniqueConstraint(
                fields=["resource_type", "resource_id"],
                name="uq_embedding_resource",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.resource_type}:{self.resource_id}"

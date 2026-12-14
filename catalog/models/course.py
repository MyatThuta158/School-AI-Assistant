"""Course catalog entities defined by docs/Design_Diagram/ERD&ClassDig.drawio.

Table names are the ERD's names, not Django's `<app>_<model>` defaults, so the
database stays recognisable next to the design document.
"""

import uuid

from django.db import models

from catalog.models.vector import VectorField

# all-MiniLM-L6-v2 emits 384 floats; the column type carries the dimension.
EMBEDDING_DIMENSION = 384


class Course(models.Model):
    course_id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    course_name = models.CharField(max_length=500)
    course_description = models.TextField(blank=True, default="")
    course_fees = models.DecimalField(max_digits=10, decimal_places=2)
    course_type = models.CharField(max_length=50)
    # Sentence vector of name + description + type (catalog/services/embeddings.py). Nullable:
    # NOT NULL cannot be added to a populated table, and rows written without an embedding
    # (admin, shell, bulk_load) legitimately have none until refresh_embeddings runs.
    embedding = VectorField(
        dim=EMBEDDING_DIMENSION,
        null=True,
        blank=True,
        editable=False,
        db_column="embedding",
    )

    class Meta:
        db_table = "Course"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(course_fees__gte=0),
                name="ck_course_fees_non_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["course_name"], name="ix_course_name"),
            models.Index(fields=["course_type"], name="ix_course_type"),
        ]

    def __str__(self) -> str:
        return self.course_name

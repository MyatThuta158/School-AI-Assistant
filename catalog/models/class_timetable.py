import uuid

from django.db import models

from catalog.models.course import EMBEDDING_DIMENSION, Course
from catalog.models.vector import VectorField


class ClassTimetable(models.Model):
    class_timetable_id = models.UUIDField(
        primary_key=True, default=uuid.uuid7, editable=False
    )
    class_timetable_date = models.DateTimeField()
    class_timetable_from = models.TimeField()
    class_timetable_to = models.TimeField()
    class_timetable_max_student = models.PositiveIntegerField()
    # Covered by uq_timetable_slot's leading column; a separate FK index would be redundant.
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="timetable_entries",
        db_index=False,
    )
    # Vector of date + from + to + max students. See Course.embedding for why it is nullable.
    embedding = VectorField(
        dim=EMBEDDING_DIMENSION,
        null=True,
        blank=True,
        editable=False,
        db_column="embedding",
    )

    class Meta:
        db_table = "Class_Timetable"
        verbose_name = "Class timetable"
        verbose_name_plural = "Class timetables"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    class_timetable_from__lt=models.F("class_timetable_to")
                ),
                name="ck_timetable_from_before_to",
            ),
            models.CheckConstraint(
                condition=models.Q(class_timetable_max_student__gt=0),
                name="ck_timetable_capacity_positive",
            ),
            # One class per course per date per start time. Its leading columns also serve
            # course-only and course+date filters, so no separate FK index is needed.
            models.UniqueConstraint(
                fields=["course", "class_timetable_date", "class_timetable_from"],
                name="uq_timetable_slot",
            ),
        ]
        indexes = [
            # Date-led index for "all classes on/after D": the unique slot index starts with
            # course_id, so its leftmost prefix cannot serve a date-only range filter.
            models.Index(
                fields=["class_timetable_date", "class_timetable_from"],
                name="ix_timetable_date",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.course.course_name} on {self.class_timetable_date} "
            f"{self.class_timetable_from}-{self.class_timetable_to}"
        )

"""Course catalog entities defined by docs/Design_Diagram/ERD&ClassDig.drawio.

Table names are the ERD's names, not Django's `<app>_<model>` defaults, so the
database stays recognisable next to the design document.
"""

import uuid

from django.db import models


class Course(models.Model):
    course_id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    course_name = models.CharField(max_length=500)
    course_description = models.TextField(blank=True, default="")
    course_fees = models.DecimalField(max_digits=10, decimal_places=2)
    course_type = models.CharField(max_length=50)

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


class Faq(models.Model):
    faq_id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    faq_question = models.TextField()
    faq_answer = models.TextField()
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="faqs")

    class Meta:
        db_table = "FAQ"
        verbose_name = "FAQ"
        verbose_name_plural = "FAQs"

    def __str__(self) -> str:
        return self.faq_question


class ClassTimetable(models.Model):
    class_timetable_id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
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

    class Meta:
        db_table = "Class_Timetable"
        verbose_name = "Class timetable"
        verbose_name_plural = "Class timetables"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(class_timetable_from__lt=models.F("class_timetable_to")),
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
        return f"{self.course.course_name} on {self.class_timetable_date:%Y-%m-%d} {self.class_timetable_from:%H:%M}"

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

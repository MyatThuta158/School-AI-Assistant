"""Course catalog entities defined by docs/Design_Diagram/ERD&ClassDig.drawio.

Table names are the ERD's names, not Django's `<app>_<model>` defaults, so the database
stays recognisable next to the design document.

Import order matters: `course` defines nothing that depends on its siblings, while
`faq` and `class_timetable` import `Course` from it. Re-exporting the names here keeps
`from catalog.models import Course, Faq, ClassTimetable` working for every caller and
keeps the app's model registry identical to the single-module layout.

Each catalog row also owns an `embedding` VECTOR(384) column. It is deliberately not a
model field (mssql-django has no VectorField and a stand-in type would lie about the
column): catalog/services/embeddings.py owns every vector read and write.
"""

from catalog.models.class_timetable import ClassTimetable
from catalog.models.course import Course
from catalog.models.faq import Faq

__all__ = ["ClassTimetable", "Course", "Faq"]

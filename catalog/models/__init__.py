"""Course catalog entities defined by docs/Design_Diagram/ERD&ClassDig.drawio.

Table names are the ERD's names, not Django's `<app>_<model>` defaults, so the database
stays recognisable next to the design document.

Import order matters: `course` defines nothing that depends on its siblings, while
`faq` and `class_timetable` import `Course` from it, and `embedding` imports nothing.
(`Embedding` has no relation fields: it references catalog rows by (type, id) instead of
foreign keys, so deleting a course never dangles a trigger-level FK off the vector index.) Re-exporting the names here keeps
`from catalog.models import Course, Faq, ClassTimetable` working for every caller and
keeps the app's model registry identical to the single-module layout.
"""

from catalog.models.class_timetable import ClassTimetable
from catalog.models.course import Course
from catalog.models.embedding import Embedding
from catalog.models.faq import Faq

__all__ = ["ClassTimetable", "Course", "Embedding", "Faq"]

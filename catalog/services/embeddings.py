"""Keep each catalog row's ``embedding`` column in step with the text it represents.

Every ``Course``, ``Faq`` and ``Class_Timetable`` row stores its own 384-float vector in an
``embedding`` ``VECTOR(384)`` column. That column is deliberately not a model field --
mssql-django has no ``VectorField``, and a stand-in type would either write the wrong SQL type
or lie to the migration state -- so this module is the only place that reads or writes a
vector, and every statement is parameterised (SEC-006). See
``docs/adr/003-embeddings-per-catalog-row.md``.

The text recipes are part of the write contract: changing one changes every vector that is
rebuilt afterwards, which is why they live next to the writers rather than in the viewsets.
"""

import json
import logging
import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from django.db import connection, transaction

from catalog.embeddings import embed_texts
from catalog.models import ClassTimetable, Course, Faq

logger = logging.getLogger(__name__)

# The VECTOR(n) dimension is part of the column type, so it stays in the statement text
# (not a parameter). 384 == EMBEDDING_DIMENSION in catalog.embeddings.base and the migration
# DDL. The double CAST is verified against this database: pyodbc binds a long Python string
# as ntext, and SQL Server rejects a direct ntext -> vector conversion.
_UPDATE_SQL: dict[type, str] = {
    Course: (
        "UPDATE [Course] SET [embedding] = CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384)) "
        "WHERE [course_id] = %s"
    ),
    Faq: (
        "UPDATE [FAQ] SET [embedding] = CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384)) "
        "WHERE [faq_id] = %s"
    ),
    ClassTimetable: (
        "UPDATE [Class_Timetable] "
        "SET [embedding] = CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384)) "
        "WHERE [class_timetable_id] = %s"
    ),
}

_MISSING_SQL: dict[type, str] = {
    Course: "SELECT [course_id] FROM [Course] WHERE [embedding] IS NULL",
    Faq: "SELECT [faq_id] FROM [FAQ] WHERE [embedding] IS NULL",
    ClassTimetable: (
        "SELECT [class_timetable_id] FROM [Class_Timetable] WHERE [embedding] IS NULL"
    ),
}

# The fields each vector is built from. An update that changes only other fields (e.g.
# course_fees) does not re-embed; the CRUD hooks compare against exactly these tuples.
COURSE_EMBEDDED_FIELDS = ("course_name", "course_description", "course_type")
FAQ_EMBEDDED_FIELDS = ("faq_question", "faq_answer")
TIMETABLE_EMBEDDED_FIELDS = (
    "class_timetable_date",
    "class_timetable_from",
    "class_timetable_to",
    "class_timetable_max_student",
)


def course_text(course: Course) -> str:
    """A course as words: name, description and type -- deliberately not its fees."""
    parts = [
        course.course_name,
        course.course_description,
        f"Course type: {course.course_type}.",
    ]
    return "\n".join(part for part in parts if part)


def faq_text(faq: Faq) -> str:
    """Question and answer together: answer-only words must still match."""
    return f"Question: {faq.faq_question}\nAnswer: {faq.faq_answer}"


def timetable_text(entry: ClassTimetable) -> str:
    """A schedule row rendered as natural text -- queries describe classes in words."""
    return (
        f"Class on {entry.class_timetable_date:%Y-%m-%d} "
        f"from {entry.class_timetable_from:%H:%M} to {entry.class_timetable_to:%H:%M}, "
        f"{entry.class_timetable_max_student} seats."
    )


_TEXT_BUILDERS = {Course: course_text, Faq: faq_text, ClassTimetable: timetable_text}


def embedding_text(model: type, row: Any) -> str:
    """The text one row contributes to its own vector."""
    return _TEXT_BUILDERS[model](row)


def embed_course(course: Course) -> None:
    """Schedule this course's vector write after the surrounding transaction commits."""
    _schedule("course", Course, course.pk, course_text(course))


def embed_faq(faq: Faq) -> None:
    """Schedule this FAQ's vector write after the surrounding transaction commits."""
    _schedule("faq", Faq, faq.pk, faq_text(faq))


def embed_timetable(entry: ClassTimetable) -> None:
    """Schedule this timetable row's vector write after its transaction commits."""
    _schedule("timetable", ClassTimetable, entry.pk, timetable_text(entry))


def embedded_fields_changed(
    instance: Any, validated_data: dict[str, Any], fields: Sequence[str]
) -> bool:
    """True when saving ``validated_data`` over ``instance`` changes an embedded field.

    Called before the save: ``instance`` still holds the stored row, so only fields the
    client actually sent are compared (a PATCH of course_fees must not re-embed).
    """
    return any(
        field in validated_data and getattr(instance, field) != validated_data[field]
        for field in fields
    )


def write_vectors(
    model: type, vectors: Iterable[tuple[uuid.UUID, Sequence[float]]]
) -> int:
    """Write already-computed vectors for rows of ``model``; returns how many rows were set."""
    payload = [(json.dumps(list(vector)), pk) for pk, vector in vectors]
    if not payload:
        return 0
    with connection.cursor() as cursor:
        cursor.executemany(_UPDATE_SQL[model], payload)
    return len(payload)


def missing_embedding_ids(model: type) -> list[uuid.UUID]:
    """Primary keys of ``model`` rows whose vector is still NULL, in no particular order."""
    with connection.cursor() as cursor:
        cursor.execute(_MISSING_SQL[model])
        return [row[0] for row in cursor.fetchall()]


def _schedule(label: str, model: type, pk: uuid.UUID, text: str) -> None:
    """Run the vector write after commit, never letting its failure fail the request.

    The catalog row commits even when the embedding model is unavailable: the row simply
    keeps a NULL vector, and ``manage.py refresh_embeddings`` is the heal path.
    """

    def run() -> None:
        try:
            vector = embed_texts([text])[0]
            write_vectors(model, [(pk, vector)])
        except Exception:
            logger.exception(
                "Embedding write failed for %s %s; run 'manage.py refresh_embeddings' to heal.",
                label,
                pk,
            )

    transaction.on_commit(run)

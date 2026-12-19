"""Build each catalog row's sentence vector, so it can be saved with the row.

Every ``Course``, ``Faq`` and ``Class_Timetable`` row carries its own 384-float vector in an
``embedding`` column, declared as ``catalog.models.vector.VectorField`` and therefore part of
the model. The vector is set on the instance *before* it is saved, so the row and its vector
travel in one statement, inside one transaction: no second connection round-trip, no row that
is briefly visible without its vector. See
``docs/adr/004-embedding-in-the-row-write.md``.

This module only builds vectors (and answers "would this update change one?"). The saving
itself stays with the viewsets, so the write path is visible where the request is handled.
"""

import logging
from collections.abc import Callable, Sequence
from datetime import date, datetime, time
from typing import Any

from rest_framework import status
from rest_framework.exceptions import APIException

from catalog.embeddings import embed_texts
from catalog.models import ClassTimetable, Course, Faq

logger = logging.getLogger(__name__)


class EmbeddingUnavailable(APIException):
    """The vectors could not be built, so the write was refused instead of half-done."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The embedding model is unavailable, so this record was not saved. Try again shortly."
    default_code = "embedding_unavailable"


# The fields each vector is built from. An update that changes only other fields (e.g.
# course_fees) does not re-embed; the CRUD hooks compare exactly these.
COURSE_EMBEDDED_FIELDS = ("course_name", "course_description", "course_type")
FAQ_EMBEDDED_FIELDS = ("faq_question", "faq_answer")
TIMETABLE_EMBEDDED_FIELDS = (
    "class_timetable_date",
    "class_timetable_from",
    "class_timetable_to",
    "class_timetable_max_student",
)


# Each recipe is written against a plain field accessor, so it serves both a saved instance
# and the validated data of a row being created.
def course_text(field: Callable[[str], Any]) -> str:
    """A course as words: name, description and type -- deliberately not its fees."""
    parts = [
        field("course_name"),
        field("course_description"),
        f"Course type: {field('course_type')}.",
    ]
    return "\n".join(part for part in parts if part)


def faq_text(field: Callable[[str], Any]) -> str:
    """Question and answer together: answer-only words must still match."""
    return f"Question: {field('faq_question')}\nAnswer: {field('faq_answer')}"


def timetable_text(field: Callable[[str], Any]) -> str:
    """A schedule row rendered as natural text -- queries describe classes in words."""
    date = _as_date(field("class_timetable_date"))
    start = _as_time(field("class_timetable_from"))
    end = _as_time(field("class_timetable_to"))
    return (
        f"Class on {date:%Y-%m-%d} from {start:%H:%M} to {end:%H:%M}, "
        f"{field('class_timetable_max_student')} seats."
    )


def _as_date(value: Any) -> date:
    """Coerce a date/datetime, or its ISO text, so the recipe also serves DRF input."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def _as_time(value: Any) -> time:
    """Coerce a time, or its ISO text, so the recipe also serves DRF input."""
    if isinstance(value, time):
        return value
    return time.fromisoformat(value)


_TEXT_BUILDERS = {Course: course_text, Faq: faq_text, ClassTimetable: timetable_text}


def embedding_text(row: Any, model: type | None = None) -> str:
    """The text one row contributes to its own vector.

    ``row`` is a saved instance, or the validated data of a row that does not exist yet (a
    create: DRF builds the instance only inside ``save()``). ``model`` names the recipe for
    that second case, where the dict carries no model of its own.
    """
    getter = (
        row.get if isinstance(row, dict) else lambda field: getattr(row, field, None)
    )
    lookup = [*(model.__mro__ if model is not None else ()), *type(row).__mro__]
    for candidate in lookup:
        builder = _TEXT_BUILDERS.get(candidate)
        if builder is not None:
            return builder(getter)
    raise TypeError(f"No embedding recipe for {model or type(row).__name__}.")


def embed_row(row: Any, model: type | None = None) -> None:
    """Set ``row.embedding`` in memory: one provider call, no database access.

    The caller then saves the row once, embedding included. Any provider failure is caught
    here and re-raised as ``EmbeddingUnavailable`` (503): the vector is part of the row's
    INSERT, so a write with no vector cannot exist -- the record is not saved and can be
    retried instead of landing in the table with a NULL vector.
    """
    try:
        row.embedding = embed_texts([embedding_text(row, model)])[0]
    except Exception as exc:
        logger.exception(
            "Embedding failed; refusing to save the row without its vector."
        )
        raise EmbeddingUnavailable() from exc


def embed_payload(validated_data: dict[str, Any], model: type) -> list[float]:
    """The vector for a row that does not exist yet.

    DRF runs ``perform_create`` *before* ``serializer.save()`` builds the instance, so the
    fields to embed are the validated ones the client sent. The vector is then passed to
    ``serializer.save(embedding=...)``, which puts it on the instance the INSERT carries.
    """
    try:
        return embed_texts([embedding_text(validated_data, model)])[0]
    except Exception as exc:
        logger.exception(
            "Embedding failed; refusing to save the row without its vector."
        )
        raise EmbeddingUnavailable() from exc


def embed_rows(rows: Sequence[Any]) -> None:
    """Set ``row.embedding`` for many rows with a single provider call (backfill path).

    Raises ``EmbeddingUnavailable`` like ``embed_row``, so the management command fails with
    the same message the API returns.
    """
    if not rows:
        return
    try:
        vectors = embed_texts([embedding_text(row) for row in rows])
    except Exception as exc:
        logger.exception("Embedding failed for a batch of %d row(s).", len(rows))
        raise EmbeddingUnavailable() from exc
    for row, vector in zip(rows, vectors, strict=True):
        row.embedding = vector


def embedded_fields_changed(
    instance: Any, validated_data: dict[str, Any], fields: Sequence[str]
) -> bool:
    """True when saving ``validated_data`` over ``instance`` changes an embedded field.

    Called before the save: ``instance`` still holds the stored row, so only fields the
    client actually sent are compared (a PATCH of course_fees must not re-embed). A field
    sent unchanged is not a change; a field the instance does not have yet is.
    """
    return any(
        field in validated_data
        and getattr(instance, field, None) != validated_data[field]
        for field in fields
    )

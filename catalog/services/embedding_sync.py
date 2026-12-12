"""Keep the Embedding table in step with the catalog, one explicit call per write.

Callers: the CRUD hooks in ``catalog.api`` (the lifecycle functions at the bottom,
scheduled with ``transaction.on_commit``) and the ``refresh_embeddings`` management
command. The low-level writes raise, so a caller decides what a failure means: the
command reports it, while the CRUD lifecycle functions log it with ``logger.exception``
and let the next command run repair the row (ADR 002).

The embedded text recipes live here too, because they are part of the write contract:
change a recipe and the content hash of every row changes, which the next
``refresh_embeddings`` run picks up automatically.
"""

import hashlib
import logging
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from django.db import connection, transaction
from django.utils import timezone

from catalog.embeddings import embed_texts
from catalog.models import Embedding

logger = logging.getLogger(__name__)

# 384 == EMBEDDING_DIMENSION in catalog.embeddings.base, and the VECTOR(384) column
# DDL in migration 0004. The dimension is part of the type, so it stays in the statement
# text (not a parameter). The double CAST is verified against this database: pyodbc
# binds a long Python string as ntext, and SQL Server rejects direct ntext->vector
# conversion, so the JSON goes through nvarchar(max) first. The vector string is a
# parameter -- never interpolated into the statement (SEC-006).
_INSERT_SQL = """
    INSERT INTO [Embedding]
        ([embedding_id], [resource_type], [resource_id], [content_hash], [refreshed_at], [embedding])
    VALUES (%s, %s, %s, %s, %s, CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384)))
"""


@dataclass(frozen=True)
class EmbeddingItem:
    """One catalog row to embed: which type it is, its pk, and the text to embed."""

    resource_type: str
    resource_id: uuid.UUID
    text: str


def course_text(course) -> str:
    """What a course is, in words a similarity model can use."""
    parts = [
        course.course_name,
        f"Course type: {course.course_type}.",
        f"Fees: {course.course_fees}.",
    ]
    if course.course_description:
        parts.append(course.course_description)
    return "\n".join(parts)


def faq_text(faq) -> str:
    """The whole point: the answer must be embedded too, or answer-only words never match."""
    return f"Course: {faq.course.course_name}\nQuestion: {faq.faq_question}\nAnswer: {faq.faq_answer}"


def timetable_text(entry) -> str:
    """A schedule row rendered as natural text -- queries describe classes in words, not columns."""
    return (
        f"Course: {entry.course.course_name}. "
        f"Class on {entry.class_timetable_date:%Y-%m-%d} "
        f"from {entry.class_timetable_from:%H:%M} to {entry.class_timetable_to:%H:%M}, "
        f"{entry.class_timetable_max_student} seats."
    )


def upsert_embeddings(items, *, force: bool = False) -> int:
    """Idempotently write embedding rows for catalog rows.

    Rows whose stored content hash already matches (and not ``force``) are skipped: one
    provider call embeds everything else, batched, and the upserts commit together.
    Returns how many rows were written; 0 means the index is already in step.
    """
    if not items:
        return 0

    pending = _rows_needing_embedding(items, force=force)
    if not pending:
        return 0

    # One call for the whole batch -- the local provider encodes lists much faster
    # than one text at a time, and the http provider sends one request either way.
    vectors = embed_texts([item.text for item in pending])

    refreshed_at = timezone.now()
    with transaction.atomic():
        _delete_by_resource(pending)
        with connection.cursor() as cursor:
            cursor.executemany(
                _INSERT_SQL,
                [
                    [
                        uuid.uuid7(),
                        item.resource_type,
                        item.resource_id,
                        _content_hash(item.text),
                        refreshed_at,
                        _vector_literal(vector),
                    ]
                    for item, vector in zip(pending, vectors, strict=True)
                ],
            )
    return len(pending)


def upsert_embedding(
    resource_type: str, resource_id: uuid.UUID, text: str, *, force: bool = False
) -> bool:
    """Single-row convenience for the CRUD hooks; see upsert_embeddings."""
    return bool(
        upsert_embeddings(
            [EmbeddingItem(resource_type, resource_id, text)], force=force
        )
    )


def remove_embedding(resource_type: str, resource_id: uuid.UUID) -> bool:
    """Drop one row's vector. Returns True when a row was actually deleted."""
    deleted, _ = Embedding.objects.filter(
        resource_type=resource_type, resource_id=resource_id
    ).delete()
    return bool(deleted)


def remove_embeddings(resource_type: str, resource_ids: Iterable[uuid.UUID]) -> int:
    """Drop several vectors of one resource type in one query; returns the row count."""
    ids = list(resource_ids)
    if not ids:
        return 0
    deleted, _ = Embedding.objects.filter(
        resource_type=resource_type, resource_id__in=ids
    ).delete()
    return deleted


# --- CRUD hooks ---------------------------------------------------------------------
# The API calls exactly one of these per write path. Each schedules its work with
# transaction.on_commit: a rolled-back request never writes a vector, and a committed
# catalog row survives an embedding-provider outage (ADR 002). Failures are logged with
# the traceback and left to ``refresh_embeddings`` to heal, so CRUD never fails because
# the model or API is down.


def sync_course(course) -> None:
    """Create/update hook: re-embed the course and its children.

    A course's name is part of the FAQ and timetable text recipes, so renaming a course
    changes its children's embeddings too. Re-embedding unchanged children is cheap: the
    content hash short-circuits them.
    """
    course_id = course.pk
    _schedule(f"course {course_id}", lambda: _sync_course(course))


def sync_faq(faq) -> None:
    """Create/update hook: the FAQ's embedding follows its question/answer changes."""
    faq_id = faq.pk
    _schedule(
        f"faq {faq_id}",
        lambda: upsert_embedding(Embedding.TYPE_FAQ, faq_id, faq_text(faq)),
    )


def sync_timetable(entry) -> None:
    """Create/update hook: the schedule row's embedding follows its slot/capacity changes."""
    entry_id = entry.pk
    _schedule(
        f"timetable {entry_id}",
        lambda: upsert_embedding(
            Embedding.TYPE_TIMETABLE, entry_id, timetable_text(entry)
        ),
    )


def delete_course(course) -> None:
    """Delete a course and schedule removal of its and its cascaded children's vectors.

    The database cascades the FAQ/timetable rows, so their hooks never run. Their ids are
    collected before the delete (the related managers are unusable afterwards); the
    relational delete and the vector cleanup are still separate: cleanup runs on commit.
    """
    course_id = course.pk
    faq_ids = list(course.faqs.values_list("pk", flat=True))
    timetable_ids = list(course.timetable_entries.values_list("pk", flat=True))
    course.delete()
    _schedule(
        f"deleted course {course_id}",
        lambda: _remove_course_vectors(course_id, faq_ids, timetable_ids),
    )


def delete_faq(faq) -> None:
    """Delete a FAQ and schedule removal of its vector."""
    faq_id = faq.pk
    faq.delete()
    _schedule(
        f"deleted faq {faq_id}",
        lambda: remove_embedding(Embedding.TYPE_FAQ, faq_id),
    )


def delete_timetable(entry) -> None:
    """Delete a timetable entry and schedule removal of its vector."""
    entry_id = entry.pk
    entry.delete()
    _schedule(
        f"deleted timetable {entry_id}",
        lambda: remove_embedding(Embedding.TYPE_TIMETABLE, entry_id),
    )


def _sync_course(course) -> None:
    """One provider call for the course and every child whose text names it."""
    items = [EmbeddingItem(Embedding.TYPE_COURSE, course.pk, course_text(course))]
    items.extend(
        EmbeddingItem(Embedding.TYPE_FAQ, faq.pk, faq_text(faq))
        for faq in course.faqs.select_related("course")
    )
    items.extend(
        EmbeddingItem(Embedding.TYPE_TIMETABLE, entry.pk, timetable_text(entry))
        for entry in course.timetable_entries.select_related("course")
    )
    upsert_embeddings(items)


def _remove_course_vectors(course_id, faq_ids, timetable_ids) -> None:
    remove_embeddings(Embedding.TYPE_COURSE, [course_id])
    remove_embeddings(Embedding.TYPE_FAQ, faq_ids)
    remove_embeddings(Embedding.TYPE_TIMETABLE, timetable_ids)


def _schedule(label: str, callback: Callable[[], None]) -> None:
    """Run an embedding write after commit, never letting its failure fail the request."""

    def run() -> None:
        try:
            callback()
        except Exception:
            logger.exception(
                "Embedding sync failed for %s; run 'manage.py refresh_embeddings' to heal.",
                label,
            )

    transaction.on_commit(run)


def _rows_needing_embedding(items, *, force: bool) -> list[EmbeddingItem]:
    """The subset whose stored hash differs (or is missing), or everything when forced."""
    if force:
        return list(items)

    wanted = {}
    for item in items:
        wanted.setdefault((item.resource_type, item.resource_id), item)

    stored = {
        (row.resource_type, row.resource_id): row.content_hash
        for row in Embedding.objects.filter(
            resource_type__in={item.resource_type for item in items},
            resource_id__in=[item.resource_id for item in items],
        )
    }
    return [
        item
        for (resource_type, resource_id), item in wanted.items()
        if stored.get((resource_type, resource_id)) != _content_hash(item.text)
    ]


def _delete_by_resource(items) -> None:
    """Delete exactly the rows about to be re-inserted (the upsert half of upserts)."""
    from django.db.models import Q

    query = Q()
    for item in items:
        query |= Q(resource_type=item.resource_type, resource_id=item.resource_id)
    Embedding.objects.filter(query).delete()


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _vector_literal(vector: list[float]) -> str:
    """VECTOR accepts a JSON array string. json.dumps is verified against this database:
    exponent notation (1e-05) is accepted, so model floats need no formatting gymnastics.
    The CAST in _INSERT_SQL does the string-to-VECTOR work."""
    import json

    return json.dumps(vector)

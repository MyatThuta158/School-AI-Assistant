"""Hybrid timetable retrieval: course-name text search + cosine vector search, fused with RRF.

``Class_Timetable`` has no free-text column of its own; the text a person would type
("maths", "physics class") is the course name, while the row's embedding holds its own
date, times and capacity (see ``catalog/services/embeddings.py``). The text pass therefore
matches the course name through the foreign key, and the vector pass answers questions about
the schedule itself. Only ``search_timetables`` is public.
"""

import json
import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from django.db import DatabaseError, close_old_connections, connection, connections

from catalog.embeddings import embed_texts
from catalog.models import ClassTimetable
from catalog.selectors import text_predicates

logger = logging.getLogger(__name__)

# The function is a bounded top-k, not a paginated list: a caller asking for more is clamped.
MAX_SEARCH_LIMIT = 50
# RRF's standard damping constant. Larger values flatten the influence of the head ranks.
RRF_K = 60
# Both searches return more than the requested number of rows so a document ranked by both
# can still win the fusion.
_CANDIDATE_MULTIPLIER = 3
_MAX_CANDIDATES = 100

# One parameterised statement: the query vector is bound as a JSON array string and the
# double CAST is the conversion SQL Server accepts (see catalog/services/embeddings.py).
_VECTOR_SEARCH_SQL = """
    SELECT TOP (%s)
        t.[class_timetable_id],
        1 - VECTOR_DISTANCE(
            'cosine',
            t.[embedding],
            CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384))
        ) AS [score]
    FROM [Class_Timetable] AS t
    WHERE t.[embedding] IS NOT NULL
    ORDER BY [score] DESC, t.[class_timetable_id]
"""


def search_timetables(query: str, *, limit: int = 10) -> list[ClassTimetable]:
    """Return the timetable entries most relevant to ``query``, best first.

    Text and vector search run concurrently outside an atomic block; inside one (Django's
    ``TestCase`` fixtures) they run sequentially on the caller's connection. A failing half is
    logged and treated as an empty ranking. An empty query returns ``[]``.

    Order within the text pass is course name, then chronological (date, start), so a
    "what's on" question reads sensibly.
    """
    query = (query or "").strip()
    if not query:
        return []

    limit = max(1, min(limit, MAX_SEARCH_LIMIT))
    candidates = min(max(limit * _CANDIDATE_MULTIPLIER, limit), _MAX_CANDIDATES)

    text_ids, vector_ids = _run_searches(query, candidates)
    fused_ids = _rrf_fuse([text_ids, vector_ids], limit)
    if not fused_ids:
        return []

    rows = ClassTimetable.objects.select_related("course").in_bulk(fused_ids)
    return [rows[pk] for pk in fused_ids if pk in rows]


def _run_searches(
    query: str, candidates: int
) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
    """Run the two independent rankings and wait for both."""
    if connection.in_atomic_block:
        return _text_search(query, candidates), _vector_search(query, candidates)

    with ThreadPoolExecutor(
        max_workers=2, thread_name_prefix="timetable-search"
    ) as executor:
        text_future = executor.submit(
            _in_clean_connection, _text_search, query, candidates
        )
        vector_future = executor.submit(
            _in_clean_connection, _vector_search, query, candidates
        )
        return text_future.result(), vector_future.result()


def _in_clean_connection(
    operation: Callable[[str, int], list[uuid.UUID]], query: str, candidates: int
) -> list[uuid.UUID]:
    """Give a worker its own healthy connection and close it before leaving."""
    close_old_connections()
    try:
        return operation(query, candidates)
    finally:
        connections.close_all()


def _text_search(query: str, candidates: int) -> list[uuid.UUID]:
    """Rank entries whose course name starts with the query, then those that contain it.

    Course name is not indexed on its own; the join to ``Course`` uses its primary key and
    ``ix_course_name`` when the planner decides to start there, and the slot indexes
    (``uq_timetable_slot``, ``ix_timetable_date``) serve the chronological ordering. Both
    predicates come from ``text_predicates`` rather than ``LIKE``; see that module.
    """
    order = (
        "course__course_name",
        "class_timetable_date",
        "class_timetable_from",
        "pk",
    )
    column = "[Course].[course_name]"
    # The explicit filter is what makes Django add the Course join the raw predicate needs.
    # Values, not instances: the entries themselves are loaded once, by ``search_timetables``.
    entries = ClassTimetable.objects.filter(course__course_name__isnull=False)
    try:
        prefix_ids = list(
            text_predicates.starts_with(entries, column, query)
            .order_by(*order)
            .values_list("pk", flat=True)[:candidates]
        )
        if len(prefix_ids) >= candidates:
            return prefix_ids

        remaining = candidates - len(prefix_ids)
        contains_ids = list(
            text_predicates.contains(entries, column, query)
            .exclude(pk__in=prefix_ids)
            .order_by(*order)
            .values_list("pk", flat=True)[:remaining]
        )
    except DatabaseError:
        logger.exception(
            "Timetable text search failed; continuing without its ranking."
        )
        return []
    return prefix_ids + contains_ids


def _vector_search(query: str, candidates: int) -> list[uuid.UUID]:
    """Rank embedded timetable entries by cosine similarity to the query, nearest first."""
    try:
        query_vector = json.dumps(embed_texts([query])[0])
    except Exception:
        # A provider outage must not take the text ranking down with it.
        logger.exception(
            "Timetable query embedding failed; continuing without vector ranking."
        )
        return []

    try:
        with connection.cursor() as cursor:
            cursor.execute(_VECTOR_SEARCH_SQL, [candidates, query_vector])
            return [uuid.UUID(str(row[0])) for row in cursor.fetchall()]
    except DatabaseError:
        logger.exception(
            "Timetable vector search failed; continuing without its ranking."
        )
        return []


def _rrf_fuse(rankings: list[list[uuid.UUID]], limit: int) -> list[uuid.UUID]:
    """Merge ranked ID lists with Reciprocal Rank Fusion, best first.

    ``score(d) = sum(1 / (RRF_K + rank))`` over every ranking that contains ``d``, ranks
    starting at 1. Ties use first appearance and then the UUID.
    """
    scores: dict[uuid.UUID, float] = {}
    first_seen: dict[uuid.UUID, int] = {}

    for ranking in rankings:
        for rank, pk in enumerate(ranking, start=1):
            scores[pk] = scores.get(pk, 0.0) + 1.0 / (RRF_K + rank)
            first_seen.setdefault(pk, len(first_seen))

    ordered = sorted(
        scores,
        key=lambda pk: (-scores[pk], first_seen[pk], str(pk)),
    )
    return ordered[:limit]

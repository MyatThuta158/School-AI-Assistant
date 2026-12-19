"""Hybrid course retrieval: indexed text search + cosine vector search, fused with RRF.

The same two-signal shape as ``faq_search``: the name/description text catches the exact
words and covers rows whose vector is still ``NULL``; the embedding catches courses that
match by meaning. Only ``search_courses`` is public.
"""

import json
import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from django.db import DatabaseError, close_old_connections, connection, connections
from django.db.models import Q

from catalog.embeddings import embed_texts
from catalog.models import Course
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
        c.[course_id],
        1 - VECTOR_DISTANCE(
            'cosine',
            c.[embedding],
            CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384))
        ) AS [score]
    FROM [Course] AS c
    WHERE c.[embedding] IS NOT NULL
    ORDER BY [score] DESC, c.[course_id]
"""


def search_courses(query: str, *, limit: int = 10) -> list[Course]:
    """Return the courses most relevant to ``query``, best first.

    Text and vector search run concurrently outside an atomic block; inside one (Django's
    ``TestCase`` fixtures) they run sequentially on the caller's connection. A failing half is
    logged and treated as an empty ranking. An empty query returns ``[]``.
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

    rows = Course.objects.in_bulk(fused_ids)
    return [rows[course_id] for course_id in fused_ids if course_id in rows]


def _run_searches(
    query: str, candidates: int
) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
    """Run the two independent rankings and wait for both."""
    if connection.in_atomic_block:
        return _text_search(query, candidates), _vector_search(query, candidates)

    with ThreadPoolExecutor(
        max_workers=2, thread_name_prefix="course-search"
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
    """Rank courses whose name starts with the query first, then any name/description match.

    The prefix pass is the one ``ix_course_name`` can seek. The description is
    ``nvarchar(max)`` and cannot be indexed, so it is only part of the second, scanning pass.
    Both predicates come from ``text_predicates`` rather than ``LIKE``; see that module.
    """
    order = ("course_name", "pk")
    try:
        prefix_ids = list(
            text_predicates.starts_with(
                Course.objects.all(), "[Course].[course_name]", query
            )
            .order_by(*order)
            .values_list("pk", flat=True)[:candidates]
        )
        if len(prefix_ids) >= candidates:
            return prefix_ids

        remaining = candidates - len(prefix_ids)
        name_hits = text_predicates.contains_any(
            Course.objects.all(), "[Course].[course_name]", [query]
        ).values("pk")
        description_hits = text_predicates.contains_any(
            Course.objects.all(), "[Course].[course_description]", [query]
        ).values("pk")
        contains_ids = list(
            Course.objects.filter(Q(pk__in=name_hits) | Q(pk__in=description_hits))
            .exclude(pk__in=prefix_ids)
            .order_by(*order)
            .values_list("pk", flat=True)[:remaining]
        )
    except DatabaseError:
        logger.exception("Course text search failed; continuing without its ranking.")
        return []
    return prefix_ids + contains_ids


def _vector_search(query: str, candidates: int) -> list[uuid.UUID]:
    """Rank embedded courses by cosine similarity to the query, nearest first."""
    try:
        query_vector = json.dumps(embed_texts([query])[0])
    except Exception:
        # A provider outage must not take the text ranking down with it.
        logger.exception(
            "Course query embedding failed; continuing without vector ranking."
        )
        return []

    try:
        with connection.cursor() as cursor:
            cursor.execute(_VECTOR_SEARCH_SQL, [candidates, query_vector])
            return [uuid.UUID(str(row[0])) for row in cursor.fetchall()]
    except DatabaseError:
        logger.exception("Course vector search failed; continuing without its ranking.")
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

"""Hybrid FAQ retrieval: indexed text search + cosine vector search, fused with RRF.

The public entry point is ``search_faqs``. Everything else here is a private helper that
exists to make one of the two rankings, run the pair concurrently, or fuse their ranks.

Why two searches: the question column catches the exact words a student used and covers
rows whose vector is still ``NULL``; the embedding column catches the same intent expressed
in different words. Reciprocal Rank Fusion is rank-based, so it does not need the two
searches' scores to share a scale.

SQL Server cannot index a ``VECTOR`` column (ADR 003) and exact cosine scan is correct at
catalog scale, so the vector search reads every embedded FAQ. The question search is the one
the new ``ix_faq_question`` index accelerates: a prefix lookup can seek the index, and the
substring pass fills the rest of the candidate list. Both text predicates are built in
``catalog.selectors.text_predicates`` — see that module for why they avoid ``LIKE``.
"""

import json
import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from django.db import DatabaseError, close_old_connections, connection, connections

from catalog.embeddings import embed_texts
from catalog.models import Faq
from catalog.selectors import text_predicates

logger = logging.getLogger(__name__)

# The function is a bounded top-k, not a paginated list: a caller asking for more is clamped.
MAX_SEARCH_LIMIT = 50
# RRF's standard damping constant. Larger values flatten the influence of the head ranks.
RRF_K = 60
# Both searches return more than the requested number of rows so a document that is modestly
# ranked by both can still win the fusion.
_CANDIDATE_MULTIPLIER = 3
_MAX_CANDIDATES = 100

# One statement, parameterised: the query vector is bound as a JSON array string and the
# double CAST is the conversion SQL Server accepts (see services/embeddings.py).
_VECTOR_SEARCH_SQL = """
    SELECT TOP (%s)
        f.[faq_id],
        1 - VECTOR_DISTANCE(
            'cosine',
            f.[embedding],
            CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384))
        ) AS [score]
    FROM [FAQ] AS f
    WHERE f.[embedding] IS NOT NULL
    ORDER BY [score] DESC, f.[faq_id]
"""


def search_faqs(query: str, *, limit: int = 10) -> list[Faq]:
    """Return the FAQs most relevant to ``query``, best first.

    Text and vector search run concurrently when the caller is not inside an atomic block.
    Their ranked ID lists are merged with Reciprocal Rank Fusion and the requested window
    is loaded with ``select_related("course")``.

    Search failures are logged and treated as an empty ranking, so a vector-provider outage
    still returns text matches and vice versa. An empty question returns ``[]``. So does a
    catalog with no FAQ rows or answers; note that an exact cosine top-k always has a nearest
    embedded row, so relevance cut-offs are the caller's decision, not retrieval's.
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

    rows = Faq.objects.select_related("course").in_bulk(fused_ids)
    return [rows[faq_id] for faq_id in fused_ids if faq_id in rows]


def _run_searches(
    query: str, candidates: int
) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
    """Run the two independent rankings and wait for both."""
    # Django's TestCase keeps fixtures in an uncommitted transaction on the calling thread.
    # A new thread would get another connection and see none of those rows, so in that case
    # run on the caller's connection. Production calls are outside a transaction and use
    # the concurrent path.
    if connection.in_atomic_block:
        return _text_search(query, candidates), _vector_search(query, candidates)

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="faq-search") as executor:
        text_future = executor.submit(
            _in_clean_connection, _text_search, query, candidates
        )
        vector_future = executor.submit(
            _in_clean_connection, _vector_search, query, candidates
        )
        return text_future.result(), vector_future.result()


def _in_clean_connection(
    operation: Callable[..., list[uuid.UUID]],
    query: str,
    candidates: int,
    *args: object,
) -> list[uuid.UUID]:
    """Give a worker its own healthy connection and close it before leaving."""
    close_old_connections()
    try:
        return operation(query, candidates, *args)
    finally:
        connections.close_all()


def _text_search(query: str, candidates: int) -> list[uuid.UUID]:
    """Rank questions that start with the query first, then those that contain it.

    The prefix pass is the one ``ix_faq_question`` can seek. The substring pass is
    deliberately still present: an index cannot serve a mid-string match, and dropping
    mid-question matches would make the text side much less useful. Both predicates come
    from ``text_predicates`` rather than ``LIKE``; see that module for why.
    """
    order = ("faq_question", "pk")
    try:
        prefix_ids = list(
            text_predicates.starts_with(
                Faq.objects.all(), "[FAQ].[faq_question]", query
            )
            .order_by(*order)
            .values_list("pk", flat=True)[:candidates]
        )
        if len(prefix_ids) >= candidates:
            return prefix_ids

        remaining = candidates - len(prefix_ids)
        contains_ids = list(
            text_predicates.contains(Faq.objects.all(), "[FAQ].[faq_question]", query)
            .exclude(pk__in=prefix_ids)
            .order_by(*order)
            .values_list("pk", flat=True)[:remaining]
        )
    except DatabaseError:
        logger.exception("FAQ text search failed; continuing without its ranking.")
        return []
    return prefix_ids + contains_ids


def _vector_search(query: str, candidates: int) -> list[uuid.UUID]:
    """Rank embedded FAQs by cosine similarity to the query, nearest first."""
    try:
        query_vector = json.dumps(embed_texts([query])[0])
    except Exception:
        # A provider outage must not take the text ranking down with it.
        logger.exception(
            "FAQ query embedding failed; continuing without vector ranking."
        )
        return []

    try:
        with connection.cursor() as cursor:
            cursor.execute(_VECTOR_SEARCH_SQL, [candidates, query_vector])
            # Same normalisation as the text search: SQL Server hands the uniqueidentifier
            # back in its own casing, while Pythons from the ORM are lower-case.
            return [uuid.UUID(str(row[0])) for row in cursor.fetchall()]
    except DatabaseError:
        logger.exception("FAQ vector search failed; continuing without its ranking.")
        return []


def _rrf_fuse(rankings: list[list[uuid.UUID]], limit: int) -> list[uuid.UUID]:
    """Merge ranked ID lists with Reciprocal Rank Fusion, best first.

    ``score(d) = sum(1 / (RRF_K + rank))`` over every ranking that contains ``d``,
    with ranks starting at 1. Ties use first appearance and then the UUID, so two identical
    searches always return the same order.
    """
    scores: dict[uuid.UUID, float] = {}
    first_seen: dict[uuid.UUID, int] = {}

    for ranking in rankings:
        for rank, faq_id in enumerate(ranking, start=1):
            scores[faq_id] = scores.get(faq_id, 0.0) + 1.0 / (RRF_K + rank)
            first_seen.setdefault(faq_id, len(first_seen))

    ordered = sorted(
        scores,
        key=lambda faq_id: (-scores[faq_id], first_seen[faq_id], str(faq_id)),
    )
    return ordered[:limit]

"""Semantic-search reads over the Embedding table.

This is the only module that runs ``VECTOR_DISTANCE``. The query vector is embedded once
per request, then each requested resource type gets one parameterised query that joins the
vector row back to its catalog table for display fields. Records without an embedding row
simply do not appear: the backfill command and the write-through sync own that guarantee.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from django.db import connection

from catalog.embeddings import embed_texts
from catalog.models import Embedding

# The endpoint is a bounded top-k, not a paginated list. A client asking for more is
# clamped to this (the serializer does the same, so the response shape stays predictable).
MAX_SEARCH_LIMIT = 20


@dataclass(frozen=True)
class _Search:
    """One resource type's SQL and the mapping from its row to a response hit."""

    sql: str
    to_hit: Callable[[Any], dict[str, Any]]


def _course_hit(row) -> dict[str, Any]:
    return {
        "resource_type": Embedding.TYPE_COURSE,
        "id": str(row[0]).lower(),
        "score": round(float(row[1]), 6),
        "title": row[2],
        "summary": row[3],
        "course_type": row[4],
        "course_fees": str(row[5]),
    }


def _faq_hit(row) -> dict[str, Any]:
    return {
        "resource_type": Embedding.TYPE_FAQ,
        "id": str(row[0]).lower(),
        "score": round(float(row[1]), 6),
        "title": row[2],
        "summary": row[3],
        "course_id": str(row[4]).lower(),
        "course_name": row[5],
    }


def _timetable_hit(row) -> dict[str, Any]:
    return {
        "resource_type": Embedding.TYPE_TIMETABLE,
        "id": str(row[0]).lower(),
        "score": round(float(row[1]), 6),
        "title": row[7],
        "summary": (f"{row[2]:%Y-%m-%d} {row[3]:%H:%M}-{row[4]:%H:%M}, {row[5]} seats"),
        "course_id": str(row[6]).lower(),
        "course_name": row[7],
        "date": f"{row[2]:%Y-%m-%d}",
        "start_time": f"{row[3]:%H:%M}",
        "end_time": f"{row[4]:%H:%M}",
        "max_student": row[5],
    }


_SEARCHES = {
    Embedding.TYPE_COURSE: _Search(
        sql="""
            SELECT TOP (%s)
                e.[resource_id],
                1 - VECTOR_DISTANCE(
                    'cosine', e.[embedding],
                    CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384))
                ) AS [score],
                c.[course_name],
                c.[course_description],
                c.[course_type],
                c.[course_fees]
            FROM [Embedding] AS e
            INNER JOIN [Course] AS c ON c.[course_id] = e.[resource_id]
            WHERE e.[resource_type] = %s
            ORDER BY [score] DESC
        """,
        to_hit=_course_hit,
    ),
    Embedding.TYPE_FAQ: _Search(
        sql="""
            SELECT TOP (%s)
                e.[resource_id],
                1 - VECTOR_DISTANCE(
                    'cosine', e.[embedding],
                    CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384))
                ) AS [score],
                f.[faq_question],
                f.[faq_answer],
                f.[course_id],
                c.[course_name]
            FROM [Embedding] AS e
            INNER JOIN [FAQ] AS f ON f.[faq_id] = e.[resource_id]
            INNER JOIN [Course] AS c ON c.[course_id] = f.[course_id]
            WHERE e.[resource_type] = %s
            ORDER BY [score] DESC
        """,
        to_hit=_faq_hit,
    ),
    Embedding.TYPE_TIMETABLE: _Search(
        sql="""
            SELECT TOP (%s)
                e.[resource_id],
                1 - VECTOR_DISTANCE(
                    'cosine', e.[embedding],
                    CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR(384))
                ) AS [score],
                t.[class_timetable_date],
                t.[class_timetable_from],
                t.[class_timetable_to],
                t.[class_timetable_max_student],
                t.[course_id],
                c.[course_name]
            FROM [Embedding] AS e
            INNER JOIN [Class_Timetable] AS t ON t.[class_timetable_id] = e.[resource_id]
            INNER JOIN [Course] AS c ON c.[course_id] = t.[course_id]
            WHERE e.[resource_type] = %s
            ORDER BY [score] DESC
        """,
        to_hit=_timetable_hit,
    ),
}


def search_catalog(
    query: str, *, resource_type: str | None = None, limit: int = 10
) -> list[dict[str, Any]]:
    """Return the nearest catalog records for ``query``, best score first.

    One query per requested resource type (all three by default), each bounded to
    ``limit``; the merged list is then cut to the same bound. Embedding the query here
    means every resource type shares one provider call.
    """
    limit = max(1, min(limit, MAX_SEARCH_LIMIT))
    query_vector = _vector_literal(embed_texts([query])[0])
    resource_types = [resource_type] if resource_type else list(_SEARCHES)

    hits: list[dict[str, Any]] = []
    with connection.cursor() as cursor:
        for resource in resource_types:
            search = _SEARCHES[resource]
            cursor.execute(search.sql, [limit, query_vector, resource])
            hits.extend(search.to_hit(row) for row in cursor.fetchall())

    hits.sort(key=lambda hit: hit["score"], reverse=True)
    return hits[:limit]


def _vector_literal(vector: list[float]) -> str:
    """VECTOR accepts a JSON array string; the SQL CAST does the string-to-vector work."""
    return json.dumps(vector)

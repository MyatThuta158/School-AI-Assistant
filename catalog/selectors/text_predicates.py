"""Text predicates shared by the hybrid searches.

Why these are raw-SQL predicates instead of the obvious ``__istartswith`` / ``__icontains``
lookups: this project's SQL Server answers ``LIKE`` unreliably. On a fresh connection,
``nvarchar 'Mathematics' LIKE 'Maths%'`` returns 0 while ``LIKE 'Mathe%'`` and
``LIKE 'Mathematics%'`` return 1 — with parameters and literals alike, independent of the
database's case-insensitive collation. The text half of every hybrid search would then
silently return nothing for perfectly good prefixes.

These predicates get the same case-insensitive semantics from functions that behave
correctly, and the prefix form still lets the planner seek the leading index column. The
term is bound as a parameter; ``CHARINDEX`` treats ``%``, ``_`` and ``[`` as wildcards, so a
query containing them stays a fuzzy match rather than an error.

``__extra`` is an internal ORM escape hatch, which is why the few predicates needed are
written once, here, instead of being open-coded in each selector.
"""

from django.db.models import QuerySet


def starts_with(queryset: QuerySet, column: str, term: str) -> QuerySet:
    """Rows whose ``column`` begins with ``term``, case-insensitively."""
    return queryset.extra(where=[f"CHARINDEX(%s, {column}) = 1"], params=[term])


def contains(queryset: QuerySet, column: str, term: str) -> QuerySet:
    """Rows whose ``column`` contains ``term`` anywhere, case-insensitively."""
    return queryset.extra(where=[f"CHARINDEX(%s, {column}) > 0"], params=[term])


def contains_any(queryset: QuerySet, column: str, terms: list[str]) -> QuerySet:
    """Rows whose ``column`` contains at least one of ``terms``."""
    if not terms:
        return queryset.none()
    clause = " OR ".join([f"CHARINDEX(%s, {column}) > 0"] * len(terms))
    return queryset.extra(where=[f"({clause})"], params=list(terms))

"""Read-side queries for the catalog app.

Selectors own reads: the semantic-search SQL lives here, views only call it.
"""

from catalog.selectors.vector_search import MAX_SEARCH_LIMIT, search_catalog

__all__ = ["MAX_SEARCH_LIMIT", "search_catalog"]

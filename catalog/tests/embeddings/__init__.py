"""Tests for the embedding pipeline: providers, sync, the backfill command and search.

Every class here runs with the deterministic ``fake`` provider, so the suite stays
offline and fast (the repo's testing rules: no network, no model downloads). The
existing CRUD tests in ``catalog/tests/api/`` are not affected: their TestCase
transactions suppress ``on_commit`` callbacks, so they never touch a provider at all.
"""

from catalog.tests import CatalogAPITestCase

__all__ = ["CatalogAPITestCase"]

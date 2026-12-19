"""Catalog read-side queries.

Selectors own reads, the same way ``catalog.services`` owns writes. Keeping the hybrid
search here means no view or serializer has to know how the two rankings are produced or
fused.
"""

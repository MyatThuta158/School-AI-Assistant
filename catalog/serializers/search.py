"""Request/response shaping for semantic search."""

from rest_framework import serializers

from catalog.models import Embedding
from catalog.selectors.vector_search import MAX_SEARCH_LIMIT


class SemanticSearchQuerySerializer(serializers.Serializer):
    """Validate ``?q=&type=&limit=``; errors stay field-keyed like every other endpoint.

    ``limit`` above the cap is clamped (not rejected): the endpoint is a bounded top-k,
    so "give me 100" simply yields the maximum 20 rather than a validation error.
    """

    q = serializers.CharField(max_length=500)
    type = serializers.ChoiceField(choices=Embedding.RESOURCE_TYPES, required=False)
    limit = serializers.IntegerField(required=False, default=10, min_value=1)

    def validate_limit(self, value: int) -> int:
        return min(value, MAX_SEARCH_LIMIT)

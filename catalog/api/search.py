"""Public semantic-search endpoint: the read path the AI assistant will ground on.

The view is thin: validate the query parameters, call the selector, return its ranked
hits. It is public because it inherits the project-wide permission policy (public reads,
staff-only writes), like every other read endpoint.
"""

from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.selectors import search_catalog
from catalog.serializers.search import SemanticSearchQuerySerializer


class SemanticSearchView(APIView):
    """GET /api/v1/search/?q=...&type=...&limit=..."""

    def get(self, request):
        params = SemanticSearchQuerySerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        query = params.validated_data

        hits = search_catalog(
            query["q"],
            resource_type=query.get("type"),
            limit=query["limit"],
        )
        return Response({"query": query["q"], "count": len(hits), "results": hits})

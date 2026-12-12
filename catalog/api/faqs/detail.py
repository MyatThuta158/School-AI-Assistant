"""``GET /api/v1/faqs/{id}/`` — read one FAQ."""

from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import Faq
from catalog.serializers import FaqSerializer


class FaqDetailView(BaseResourceView):
    """Return a single FAQ by ``faq_id``."""

    queryset = Faq.objects.select_related("course")
    serializer_class = FaqSerializer

    def get(self, request, pk):
        return Response(self.get_serializer(self.get_object(pk)).data)

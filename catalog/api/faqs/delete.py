"""``DELETE /api/v1/faqs/{id}/`` — delete a FAQ."""

from rest_framework import status
from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import Faq
from catalog.serializers import FaqSerializer


class FaqDestroyView(BaseResourceView):
    """Delete a FAQ. Its course is untouched."""

    queryset = Faq.objects.select_related("course")
    serializer_class = FaqSerializer

    def delete(self, request, pk):
        self.get_object(pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

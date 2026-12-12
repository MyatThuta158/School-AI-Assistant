"""``PUT`` / ``PATCH /api/v1/faqs/{id}/`` — replace or amend a FAQ."""

from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import Faq
from catalog.serializers import FaqSerializer


class FaqUpdateView(BaseResourceView):
    """Update a FAQ. ``PUT`` replaces every field, ``PATCH`` amends only those sent."""

    queryset = Faq.objects.select_related("course")
    serializer_class = FaqSerializer

    def put(self, request, pk):
        return self._save(request, pk, partial=False)

    def patch(self, request, pk):
        return self._save(request, pk, partial=True)

    def _save(self, request, pk, partial):
        faq = self.get_object(pk)
        serializer = self.get_serializer(faq, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(faq, field, value)
        faq.save()
        return Response(FaqSerializer(faq).data)

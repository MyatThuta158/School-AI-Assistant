"""``POST /api/v1/faqs/`` — create a FAQ."""

from rest_framework import status
from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import Faq
from catalog.serializers import FaqSerializer


class FaqCreateView(BaseResourceView):
    """Create a FAQ. Staff only, enforced by ``BaseResourceView``."""

    queryset = Faq.objects.select_related("course")
    serializer_class = FaqSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        faq = Faq.objects.create(**serializer.validated_data)
        return Response(FaqSerializer(faq).data, status=status.HTTP_201_CREATED)

"""CRUD for course FAQs."""

from rest_framework import viewsets

from catalog.models import Faq
from catalog.serializers import FaqSerializer


class FaqViewSet(viewsets.ModelViewSet):
    """CRUD for course FAQs."""

    serializer_class = FaqSerializer
    # nvarchar(max), so this is a LIKE scan — fine now, revisit with full-text or vectors.
    search_fields = ["faq_question", "faq_answer"]
    ordering_fields = ["faq_question"]

    def get_queryset(self):
        # select_related: the serializer reads course.course_name (avoids N+1).
        # Explicit ordering: keeps pagination stable without a model Meta change.
        return Faq.objects.select_related("course").order_by("course__course_name", "pk")

"""``GET /api/v1/faqs/`` — the FAQ collection."""

from catalog.api.base import BaseResourceView, uuid_param
from catalog.models import Faq
from catalog.serializers import FaqSerializer


class FaqListView(BaseResourceView):
    """List FAQs, optionally filtered by ``?course=``, searched or ordered."""

    queryset = Faq.objects.select_related("course")
    serializer_class = FaqSerializer
    # nvarchar(max), so this is a LIKE scan — fine now, revisit with full-text or vectors.
    search_fields = ["faq_question", "faq_answer"]
    ordering_fields = ["faq_question"]
    ordering = ["faq_question"]

    def get_queryset(self):
        queryset = super().get_queryset()
        course = uuid_param(self.request.query_params, "course")
        if course:
            queryset = queryset.filter(course_id=course)
        return queryset

    def get(self, request):
        return self.listing(self.get_queryset())

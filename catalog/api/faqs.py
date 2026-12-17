"""CRUD for course FAQs."""

import logging

from django.db import DatabaseError
from rest_framework import viewsets
from rest_framework.exceptions import APIException

from catalog.models import Faq
from catalog.serializers import FaqSerializer
from catalog.services.embeddings import (
    FAQ_EMBEDDED_FIELDS,
    embed_payload,
    embed_row,
    embedded_fields_changed,
)

logger = logging.getLogger(__name__)


class FaqViewSet(viewsets.ModelViewSet):
    """CRUD for course FAQs."""

    serializer_class = FaqSerializer
    # This `?search=` filter is a LIKE scan over both columns. Hybrid ranking (text + vector
    # over the question column's index) is catalog/selectors/faq_search.py, not this filter.
    search_fields = ["faq_question", "faq_answer"]
    ordering_fields = ["faq_question"]

    def get_queryset(self):
        # select_related: the serializer reads course.course_name (avoids N+1).
        # Explicit ordering: keeps pagination stable without a model Meta change.
        return Faq.objects.select_related("course").order_by(
            "course__course_name", "pk"
        )

    def perform_create(self, serializer):
        # One INSERT carrying the question, the answer and the vector. An embedding failure
        # is already a 503 from `embed_payload`; this guard covers the database.
        try:
            embedding = embed_payload(serializer.validated_data, Faq)
            serializer.save(embedding=embedding)
        except DatabaseError as exc:
            logger.exception("Saving an FAQ failed; the request changes nothing.")
            raise APIException("The FAQ could not be saved. Please try again.") from exc

    def perform_update(self, serializer):
        changed = embedded_fields_changed(
            serializer.instance, serializer.validated_data, FAQ_EMBEDDED_FIELDS
        )
        try:
            if changed:
                embed_row(serializer.instance, Faq)
            serializer.save()
        except DatabaseError as exc:
            logger.exception("Updating FAQ %s failed.", serializer.instance.pk)
            raise APIException(
                "The FAQ could not be updated. Please try again."
            ) from exc

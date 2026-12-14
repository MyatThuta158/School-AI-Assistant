"""CRUD for courses."""

import logging

from django.db import DatabaseError
from rest_framework import viewsets
from rest_framework.exceptions import APIException

from catalog.models import Course
from catalog.serializers import CourseSerializer
from catalog.services.embeddings import (
    COURSE_EMBEDDED_FIELDS,
    embed_payload,
    embed_row,
    embedded_fields_changed,
)

logger = logging.getLogger(__name__)


class CourseViewSet(viewsets.ModelViewSet):
    """CRUD for courses."""

    serializer_class = CourseSerializer
    # `filter_backends` comes from DEFAULT_FILTER_BACKENDS (SearchFilter, OrderingFilter),
    # but both read their allowlist from the view -- without these they filter nothing.
    search_fields = ["course_name", "course_description"]
    ordering_fields = ["course_name", "course_fees", "course_type"]

    def get_queryset(self):
        # Explicit ordering keeps pagination stable without a model Meta change
        # (which would require a migration).
        return Course.objects.order_by("course_name", "pk")

    def perform_create(self, serializer):
        # The vector is built from the validated data before the INSERT (DRF has not created
        # the instance yet) and handed to save(), so the row and its vector travel in one
        # statement, one transaction. An embedding failure is already a 503 from the service;
        # here the database itself is guarded.
        try:
            embedding = embed_payload(serializer.validated_data, Course)
            serializer.save(embedding=embedding)
        except DatabaseError as exc:
            logger.exception("Saving a course failed; the request changes nothing.")
            raise APIException(
                "The course could not be saved. Please try again."
            ) from exc

    def perform_update(self, serializer):
        # Compare before save: serializer.instance is still the stored row here, so an edit
        # that leaves name/description/type alone (fees, say) does not re-embed.
        changed = embedded_fields_changed(
            serializer.instance, serializer.validated_data, COURSE_EMBEDDED_FIELDS
        )
        try:
            if changed:
                embed_row(serializer.instance, Course)
            serializer.save()
        except DatabaseError as exc:
            logger.exception("Updating course %s failed.", serializer.instance.pk)
            raise APIException(
                "The course could not be updated. Please try again."
            ) from exc

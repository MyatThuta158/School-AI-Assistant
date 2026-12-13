"""CRUD for courses."""

from rest_framework import viewsets

from catalog.models import Course
from catalog.serializers import CourseSerializer
from catalog.services.embeddings import (
    COURSE_EMBEDDED_FIELDS,
    embed_course,
    embedded_fields_changed,
)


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
        serializer.save()
        embed_course(serializer.instance)

    def perform_update(self, serializer):
        # Compare before save: serializer.instance is still the stored row here, so an edit
        # that leaves name/description/type alone (fees, say) does not re-embed.
        changed = embedded_fields_changed(
            serializer.instance, serializer.validated_data, COURSE_EMBEDDED_FIELDS
        )
        serializer.save()
        if changed:
            embed_course(serializer.instance)

"""CRUD for courses."""

from rest_framework import viewsets

from catalog.models import Course
from catalog.serializers import CourseSerializer
from catalog.services.embedding_sync import delete_course, sync_course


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
        sync_course(serializer.instance)

    def perform_update(self, serializer):
        serializer.save()
        sync_course(serializer.instance)

    def perform_destroy(self, instance):
        # The service collects child ids before deleting (the DB cascades those rows).
        delete_course(instance)

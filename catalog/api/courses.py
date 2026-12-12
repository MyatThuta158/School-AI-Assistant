"""CRUD for courses."""

from rest_framework import viewsets

from catalog.models import Course
from catalog.serializers import CourseSerializer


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

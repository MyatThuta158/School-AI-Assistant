"""CRUD for courses."""

from rest_framework import viewsets

from catalog.models import Course
from catalog.serializers import CourseSerializer


class CourseViewSet(viewsets.ModelViewSet):
    """CRUD for courses."""

    serializer_class = CourseSerializer

    def get_queryset(self):
        # Explicit ordering keeps pagination stable without a model Meta change
        # (which would require a migration).
        return Course.objects.order_by("course_name", "pk")

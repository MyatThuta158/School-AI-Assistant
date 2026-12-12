"""``GET /api/v1/courses/`` — the course collection."""

from catalog.api.base import BaseResourceView
from catalog.models import Course
from catalog.serializers import CourseSerializer


class CourseListView(BaseResourceView):
    """List courses, optionally filtered by ``?course_type=``, searched or ordered."""

    queryset = Course.objects.all()
    serializer_class = CourseSerializer
    search_fields = ["course_name", "course_description"]
    ordering_fields = ["course_name", "course_fees", "course_type"]
    ordering = ["course_name"]

    def get_queryset(self):
        queryset = super().get_queryset()
        course_type = self.request.query_params.get("course_type")
        if course_type:
            queryset = queryset.filter(course_type__iexact=course_type)
        return queryset

    def get(self, request):
        return self.listing(self.get_queryset())

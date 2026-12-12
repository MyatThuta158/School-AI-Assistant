"""``GET /api/v1/courses/{id}/`` — read one course."""

from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import Course
from catalog.serializers import CourseSerializer


class CourseDetailView(BaseResourceView):
    """Return a single course by ``course_id``."""

    queryset = Course.objects.all()
    serializer_class = CourseSerializer

    def get(self, request, pk):
        course = self.get_object(pk)
        return Response(self.get_serializer(course).data)

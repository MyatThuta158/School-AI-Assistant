"""``DELETE /api/v1/courses/{id}/`` — delete a course."""

from rest_framework import status
from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import Course
from catalog.serializers import CourseSerializer


class CourseDestroyView(BaseResourceView):
    """Delete a course. Its FAQs and timetable rows go with it via the FK cascade."""

    queryset = Course.objects.all()
    serializer_class = CourseSerializer

    def delete(self, request, pk):
        course = self.get_object(pk)
        course.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

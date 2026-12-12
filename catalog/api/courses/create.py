"""``POST /api/v1/courses/`` — create a course."""

from rest_framework import status
from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import Course
from catalog.serializers import CourseSerializer


class CourseCreateView(BaseResourceView):
    """Create a course. Staff only, enforced by ``BaseResourceView``."""

    queryset = Course.objects.all()
    serializer_class = CourseSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Explicit ORM call rather than serializer.save(): the write is meant to be visible.
        course = Course.objects.create(**serializer.validated_data)
        return Response(CourseSerializer(course).data, status=status.HTTP_201_CREATED)

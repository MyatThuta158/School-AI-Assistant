"""``PUT`` / ``PATCH /api/v1/courses/{id}/`` — replace or amend a course."""

from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import Course
from catalog.serializers import CourseSerializer


class CourseUpdateView(BaseResourceView):
    """Update a course. ``PUT`` replaces every field, ``PATCH`` amends only those sent."""

    queryset = Course.objects.all()
    serializer_class = CourseSerializer

    def put(self, request, pk):
        return self._save(request, pk, partial=False)

    def patch(self, request, pk):
        return self._save(request, pk, partial=True)

    def _save(self, request, pk, partial):
        course = self.get_object(pk)
        serializer = self.get_serializer(course, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(course, field, value)
        course.save()
        return Response(CourseSerializer(course).data)

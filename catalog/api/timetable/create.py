"""``POST /api/v1/timetable/`` — create a class slot."""

from rest_framework import status
from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import ClassTimetable
from catalog.serializers import ClassTimetableSerializer


class TimetableCreateView(BaseResourceView):
    """Create a class slot. Staff only, enforced by ``BaseResourceView``."""

    queryset = ClassTimetable.objects.select_related("course")
    serializer_class = ClassTimetableSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = ClassTimetable.objects.create(**serializer.validated_data)
        return Response(
            ClassTimetableSerializer(entry).data, status=status.HTTP_201_CREATED
        )

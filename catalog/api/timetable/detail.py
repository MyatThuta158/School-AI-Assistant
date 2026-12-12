"""``GET /api/v1/timetable/{id}/`` — read one class slot."""

from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import ClassTimetable
from catalog.serializers import ClassTimetableSerializer


class TimetableDetailView(BaseResourceView):
    """Return a single class slot by ``class_timetable_id``."""

    queryset = ClassTimetable.objects.select_related("course")
    serializer_class = ClassTimetableSerializer

    def get(self, request, pk):
        return Response(self.get_serializer(self.get_object(pk)).data)

"""``DELETE /api/v1/timetable/{id}/`` — delete a class slot."""

from rest_framework import status
from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import ClassTimetable
from catalog.serializers import ClassTimetableSerializer


class TimetableDestroyView(BaseResourceView):
    """Delete a class slot. Its course is untouched."""

    queryset = ClassTimetable.objects.select_related("course")
    serializer_class = ClassTimetableSerializer

    def delete(self, request, pk):
        self.get_object(pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

"""``PUT`` / ``PATCH /api/v1/timetable/{id}/`` — replace or amend a class slot."""

from rest_framework.response import Response

from catalog.api.base import BaseResourceView
from catalog.models import ClassTimetable
from catalog.serializers import ClassTimetableSerializer


class TimetableUpdateView(BaseResourceView):
    """Update a class slot. ``PUT`` replaces, ``PATCH`` amends only the fields sent."""

    queryset = ClassTimetable.objects.select_related("course")
    serializer_class = ClassTimetableSerializer

    def put(self, request, pk):
        return self._save(request, pk, partial=False)

    def patch(self, request, pk):
        return self._save(request, pk, partial=True)

    def _save(self, request, pk, partial):
        entry = self.get_object(pk)
        serializer = self.get_serializer(entry, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(entry, field, value)
        entry.save()
        return Response(ClassTimetableSerializer(entry).data)

"""``GET /api/v1/timetable/`` — the class timetable collection."""

from catalog.api.base import BaseResourceView, day_ceiling, parse_day, uuid_param
from catalog.models import ClassTimetable
from catalog.serializers import ClassTimetableSerializer


class TimetableListView(BaseResourceView):
    """List class slots, optionally filtered by ``?course=``, ``?date_from=``/``?date_to=``."""

    queryset = ClassTimetable.objects.select_related("course")
    serializer_class = ClassTimetableSerializer
    ordering_fields = [
        "class_timetable_date",
        "class_timetable_from",
        "class_timetable_max_student",
    ]
    ordering = ["class_timetable_date", "class_timetable_from"]

    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params

        course = uuid_param(params, "course")
        if course:
            queryset = queryset.filter(course_id=course)

        date_from = parse_day(params.get("date_from"), "date_from")
        if date_from is not None:
            queryset = queryset.filter(class_timetable_date__gte=date_from)

        date_to = parse_day(params.get("date_to"), "date_to")
        if date_to is not None:
            # Inclusive: everything before the start of the following day. Do not
            # "simplify" this to __lte — that was a regression fixed in work item 003.
            queryset = queryset.filter(class_timetable_date__lt=day_ceiling(date_to))

        return queryset

    def get(self, request):
        return self.listing(self.get_queryset())

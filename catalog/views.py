"""Catalog API endpoints.

Each viewset exposes list / retrieve / create / update / destroy for one resource.
Filtering is explicit query-parameter handling rather than a filter backend, because the
set of supported filters is small and the query plans are easier to reason about.
"""

import uuid
from datetime import date, datetime, time, timedelta

from django.utils import timezone
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError

from catalog.models import ClassTimetable, Course, Faq
from catalog.serializers import ClassTimetableSerializer, CourseSerializer, FaqSerializer


def _uuid_param(params, name):
    """Parse a UUID query parameter, turning a malformed value into a 400."""
    value = params.get(name)
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ValidationError({name: "Expected a UUID."}) from exc


class CourseViewSet(viewsets.ModelViewSet):
    """GET/POST /api/v1/courses/  ·  GET/PUT/PATCH/DELETE /api/v1/courses/{id}/"""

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


class FaqViewSet(viewsets.ModelViewSet):
    """GET/POST /api/v1/faqs/  ·  GET/PUT/PATCH/DELETE /api/v1/faqs/{id}/"""

    queryset = Faq.objects.select_related("course").all()
    serializer_class = FaqSerializer
    # nvarchar(max), so this is a LIKE scan — fine now, revisit with full-text or vectors.
    search_fields = ["faq_question", "faq_answer"]
    ordering_fields = ["faq_question"]
    ordering = ["faq_question"]

    def get_queryset(self):
        queryset = super().get_queryset()
        course = _uuid_param(self.request.query_params, "course")
        if course:
            queryset = queryset.filter(course_id=course)
        return queryset


class ClassTimetableViewSet(viewsets.ModelViewSet):
    """GET/POST /api/v1/timetable/  ·  GET/PUT/PATCH/DELETE /api/v1/timetable/{id}/"""

    queryset = ClassTimetable.objects.select_related("course").all()
    serializer_class = ClassTimetableSerializer
    ordering_fields = ["class_timetable_date", "class_timetable_from", "class_timetable_max_student"]
    ordering = ["class_timetable_date", "class_timetable_from"]

    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params

        course = _uuid_param(params, "course")
        if course:
            queryset = queryset.filter(course_id=course)

        date_from = self._parse_day(params.get("date_from"), "date_from")
        if date_from is not None:
            queryset = queryset.filter(class_timetable_date__gte=date_from)

        date_to = self._parse_day(params.get("date_to"), "date_to")
        if date_to is not None:
            # Inclusive: everything before the start of the following day.
            queryset = queryset.filter(class_timetable_date__lt=date_to + timedelta(days=1))

        return queryset

    @staticmethod
    def _parse_day(value, param):
        if not value:
            return None
        try:
            day = date.fromisoformat(value)
        except ValueError as exc:
            raise ValidationError({param: "Expected an ISO date, e.g. 2026-03-01."}) from exc
        return timezone.make_aware(datetime.combine(day, time.min))


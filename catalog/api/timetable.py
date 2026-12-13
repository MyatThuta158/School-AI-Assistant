"""CRUD for class timetable entries."""

from django.db import IntegrityError, transaction
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError

from catalog.models import ClassTimetable
from catalog.serializers import ClassTimetableSerializer
from catalog.services.embeddings import (
    TIMETABLE_EMBEDDED_FIELDS,
    embed_timetable,
    embedded_fields_changed,
)

# Same text the serializer's clash check uses, so a race treated here reads identically.
SLOT_TAKEN = {
    "class_timetable_from": ["This course already has a class at that date and time."]
}


class ClassTimetableViewSet(viewsets.ModelViewSet):
    """CRUD for class timetable entries."""

    serializer_class = ClassTimetableSerializer
    ordering_fields = [
        "class_timetable_date",
        "class_timetable_from",
        "class_timetable_max_student",
    ]

    def get_queryset(self):
        # select_related: the serializer reads course.course_name (avoids N+1).
        # Explicit ordering: keeps pagination stable without a model Meta change.
        return ClassTimetable.objects.select_related("course").order_by(
            "class_timetable_date", "class_timetable_from", "pk"
        )

    def perform_create(self, serializer):
        self._save(serializer)
        embed_timetable(serializer.instance)

    def perform_update(self, serializer):
        changed = embedded_fields_changed(
            serializer.instance, serializer.validated_data, TIMETABLE_EMBEDDED_FIELDS
        )
        self._save(serializer)
        if changed:
            embed_timetable(serializer.instance)

    def _save(self, serializer):
        """Save inside a savepoint, turning a racing constraint violation into a 400.

        ``ClassTimetableSerializer.validate()`` checks for a slot clash before saving, but two
        concurrent requests can both pass that check. The database's ``uq_timetable_slot`` then
        rejects the insert with ``IntegrityError``, which would surface as a 500. Wrapping the
        save in ``transaction.atomic()`` keeps the request's transaction usable after the
        failure; only ``IntegrityError`` is caught, so unrelated errors stay visible.
        """
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError as exc:
            if "uq_timetable_slot" in f"{exc}{exc.args}":
                raise ValidationError(SLOT_TAKEN) from exc
            # A CHECK constraint or NOT NULL: still a client error, not a 500.
            raise ValidationError(
                {"detail": "The database rejected these values."}
            ) from exc

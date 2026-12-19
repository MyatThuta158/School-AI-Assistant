"""CRUD for class timetable entries."""

import logging

from django.db import DatabaseError, IntegrityError, transaction
from rest_framework import viewsets
from rest_framework.exceptions import APIException, ValidationError

from catalog.models import ClassTimetable
from catalog.serializers import ClassTimetableSerializer
from catalog.services.embeddings import (
    TIMETABLE_EMBEDDED_FIELDS,
    embed_payload,
    embed_row,
    embedded_fields_changed,
)

logger = logging.getLogger(__name__)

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
        # One INSERT carrying date/from/to/seats and the vector. An embedding failure is a
        # 503 from `embed_payload`; `_save` guards the database.
        embedding = embed_payload(serializer.validated_data, ClassTimetable)
        self._save(serializer, embedding=embedding)

    def perform_update(self, serializer):
        if embedded_fields_changed(
            serializer.instance, serializer.validated_data, TIMETABLE_EMBEDDED_FIELDS
        ):
            embed_row(serializer.instance, ClassTimetable)
        self._save(serializer)

    def _save(self, serializer, **kwargs):
        """Save inside a savepoint, turning a racing constraint violation into a 400.

        ``ClassTimetableSerializer.validate()`` checks for a slot clash before saving, but two
        concurrent requests can both pass that check. The database's ``uq_timetable_slot`` then
        rejects the insert with ``IntegrityError``, which would surface as a 500. Wrapping the
        save in ``transaction.atomic()`` keeps the request's transaction usable after the
        failure; the specific constraint is translated, and anything unexpected is logged and
        reported as a 500 rather than leaking a raw SQL Server error to the client.
        """
        try:
            with transaction.atomic():
                serializer.save(**kwargs)
        except IntegrityError as exc:
            if "uq_timetable_slot" in f"{exc}{exc.args}":
                raise ValidationError(SLOT_TAKEN) from exc
            # A CHECK constraint or NOT NULL: still a client error, not a 500.
            raise ValidationError(
                {"detail": "The database rejected these values."}
            ) from exc
        except DatabaseError as exc:
            logger.exception(
                "Saving a timetable entry failed; the request changes nothing."
            )
            raise APIException(
                "The timetable entry could not be saved. Please try again."
            ) from exc

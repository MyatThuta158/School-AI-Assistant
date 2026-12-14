from rest_framework import serializers

from catalog.models import ClassTimetable


class ClassTimetableSerializer(serializers.ModelSerializer):
    course_name = serializers.CharField(source="course.course_name", read_only=True)

    class Meta:
        model = ClassTimetable
        fields = [
            "class_timetable_id",
            "course",
            "course_name",
            "class_timetable_date",
            "class_timetable_from",
            "class_timetable_to",
            "class_timetable_max_student",
        ]
        read_only_fields = ["class_timetable_id"]
        # DRF builds a UniqueTogetherValidator from UniqueConstraint automatically, which
        # reports a duplicate slot as {"non_field_errors": ...}. Turning it off makes
        # validate() the single place that reports the clash, keyed on class_timetable_from.
        validators = []

    def create(self, validated_data):
        """Carry the view's vector onto the instance DRF is about to insert (see Course)."""
        embedding = getattr(self, "_pending_embedding", {})
        return super().create({**validated_data, **embedding})

    def save(self, **kwargs):
        """Save with the vector built by the view, in the row's own INSERT."""
        try:
            self._pending_embedding = (
                {"embedding": kwargs.pop("embedding")} if "embedding" in kwargs else {}
            )
            return super().save(**kwargs)
        finally:
            self._pending_embedding = {}

    def validate(self, attrs):
        """Mirror ck_timetable_from_before_to and uq_timetable_slot as 400s, not 500s."""
        current = self.instance

        def pick(field):
            if field in attrs:
                return attrs[field]
            return getattr(current, field, None)

        start = pick("class_timetable_from")
        end = pick("class_timetable_to")
        if start and end and start >= end:
            raise serializers.ValidationError(
                {"class_timetable_to": "Must be later than the start time."}
            )

        course = pick("course")
        day = pick("class_timetable_date")
        if course and day and start:
            clash = ClassTimetable.objects.filter(
                course=course,
                class_timetable_date=day,
                class_timetable_from=start,
            )
            if current is not None:
                clash = clash.exclude(pk=current.pk)
            if clash.exists():
                raise serializers.ValidationError(
                    {
                        "class_timetable_from": (
                            "This course already has a class at that date and time."
                        )
                    }
                )
        return attrs

"""Request/response shaping for the catalog API.

Serializers are the only place that knows how a model maps to JSON: views stay thin, and
validation rules mirror the database constraints so clients get a 400 instead of a 500.
"""

from rest_framework import serializers

from catalog.models import ClassTimetable, Course, Faq


class CourseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Course
        fields = [
            "course_id",
            "course_name",
            "course_description",
            "course_fees",
            "course_type",
        ]
        read_only_fields = ["course_id"]

    def validate_course_fees(self, value):
        if value < 0:
            raise serializers.ValidationError("Fees cannot be negative.")
        return value


class FaqSerializer(serializers.ModelSerializer):
    # Denormalised so a client can list FAQs without a second request per row.
    course_name = serializers.CharField(source="course.course_name", read_only=True)

    class Meta:
        model = Faq
        fields = ["faq_id", "course", "course_name", "faq_question", "faq_answer"]
        read_only_fields = ["faq_id"]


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

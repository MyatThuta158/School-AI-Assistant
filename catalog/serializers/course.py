from rest_framework import serializers

from catalog.models import Course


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

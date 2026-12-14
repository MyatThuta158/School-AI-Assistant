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

    def create(self, validated_data):
        """Carry the view's vector onto the instance DRF is about to insert.

        DRF builds the instance *inside* ``save()`` (after ``perform_create``) and passes it
        to ``create()``, so the vector has to be merged in here -- one extra dict merge, no
        extra query: the INSERT is still the single statement that stores the row.
        """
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

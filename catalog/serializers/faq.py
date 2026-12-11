from rest_framework import serializers

from catalog.models import Faq


class FaqSerializer(serializers.ModelSerializer):
    # Denormalised so a client can list FAQs without a second request per row.
    course_name = serializers.CharField(source="course.course_name", read_only=True)

    class Meta:
        model = Faq
        fields = ["faq_id", "course", "course_name", "faq_question", "faq_answer"]
        read_only_fields = ["faq_id"]

from rest_framework import serializers

from catalog.models import Faq


class FaqSerializer(serializers.ModelSerializer):
    # Denormalised so a client can list FAQs without a second request per row.
    course_name = serializers.CharField(source="course.course_name", read_only=True)

    class Meta:
        model = Faq
        fields = ["faq_id", "course", "course_name", "faq_question", "faq_answer"]
        read_only_fields = ["faq_id"]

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

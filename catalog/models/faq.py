import uuid

from django.db import models

from catalog.models.course import Course


class Faq(models.Model):
    faq_id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    faq_question = models.TextField()
    faq_answer = models.TextField()
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="faqs")

    class Meta:
        db_table = "FAQ"
        verbose_name = "FAQ"
        verbose_name_plural = "FAQs"

    def __str__(self) -> str:
        return self.faq_question

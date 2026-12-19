import uuid

from django.db import models

from catalog.models.course import EMBEDDING_DIMENSION, Course
from catalog.models.vector import VectorField


class Faq(models.Model):
    faq_id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    # Bounded so SQL Server can index it: `Text` is nvarchar(max), which SQL Server refuses
    # to use as an index key. 500 characters stays well inside its 1700-byte key limit.
    faq_question = models.CharField(max_length=500)
    faq_answer = models.TextField()
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="faqs")
    # Vector of question + answer. See Course.embedding for why it is nullable.
    embedding = VectorField(
        dim=EMBEDDING_DIMENSION,
        null=True,
        blank=True,
        editable=False,
        db_column="embedding",
    )

    class Meta:
        db_table = "FAQ"
        verbose_name = "FAQ"
        verbose_name_plural = "FAQs"
        indexes = [
            models.Index(fields=["faq_question"], name="ix_faq_question"),
        ]

    def __str__(self) -> str:
        return self.faq_question

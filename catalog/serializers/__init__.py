"""Request/response shaping for the catalog API.

Serializers are the only place that knows how a model maps to JSON: views stay thin, and
validation rules mirror the database constraints so clients get a 400 instead of a 500.

Re-exports keep `from catalog.serializers import CourseSerializer` working for views,
tests and any future caller.
"""

from catalog.serializers.chat import (
    ChatErrorSerializer,
    ChatRequestSerializer,
    ChatResponseSerializer,
)
from catalog.serializers.class_timetable import ClassTimetableSerializer
from catalog.serializers.course import CourseSerializer
from catalog.serializers.faq import FaqSerializer

__all__ = [
    "ChatErrorSerializer",
    "ChatRequestSerializer",
    "ChatResponseSerializer",
    "ClassTimetableSerializer",
    "CourseSerializer",
    "FaqSerializer",
]

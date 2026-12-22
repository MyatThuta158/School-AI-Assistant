"""API views: one ViewSet per catalog resource (routed in catalog/urls.py), plus the chatbot."""

from catalog.api.chat import ChatView
from catalog.api.courses import CourseViewSet
from catalog.api.faqs import FaqViewSet
from catalog.api.timetable import ClassTimetableViewSet

__all__ = ["ChatView", "ClassTimetableViewSet", "CourseViewSet", "FaqViewSet"]

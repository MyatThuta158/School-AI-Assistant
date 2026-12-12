"""ViewSets for the catalog app. One ViewSet per resource; the router builds the URLs."""

from catalog.api.courses import CourseViewSet
from catalog.api.faqs import FaqViewSet
from catalog.api.search import SemanticSearchView
from catalog.api.timetable import ClassTimetableViewSet

__all__ = ["ClassTimetableViewSet", "CourseViewSet", "FaqViewSet", "SemanticSearchView"]

"""Course endpoints: one class per HTTP verb, one module per operation."""

from catalog.api.courses.create import CourseCreateView
from catalog.api.courses.delete import CourseDestroyView
from catalog.api.courses.detail import CourseDetailView
from catalog.api.courses.list import CourseListView
from catalog.api.courses.update import CourseUpdateView

__all__ = [
    "CourseListView",
    "CourseCreateView",
    "CourseDetailView",
    "CourseUpdateView",
    "CourseDestroyView",
]

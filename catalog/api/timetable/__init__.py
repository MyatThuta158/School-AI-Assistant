"""Class timetable endpoints: one class per HTTP verb, one module per operation."""

from catalog.api.timetable.create import TimetableCreateView
from catalog.api.timetable.delete import TimetableDestroyView
from catalog.api.timetable.detail import TimetableDetailView
from catalog.api.timetable.list import TimetableListView
from catalog.api.timetable.update import TimetableUpdateView

__all__ = [
    "TimetableListView",
    "TimetableCreateView",
    "TimetableDetailView",
    "TimetableUpdateView",
    "TimetableDestroyView",
]

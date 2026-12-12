"""Catalog routes, mounted under /api/v1/ by config/urls.py.

Each verb is its own view class (see catalog/api/<resource>/), so the detail paths use
``dispatch_by_method`` to send GET/PUT/PATCH/DELETE to the class responsible for that
operation.
"""

from django.urls import path

from catalog.api import courses, faqs, timetable
from catalog.api.base import dispatch_by_method

CourseListDispatch = dispatch_by_method(
    {"get": courses.CourseListView, "post": courses.CourseCreateView}
)
FaqListDispatch = dispatch_by_method(
    {"get": faqs.FaqListView, "post": faqs.FaqCreateView}
)
TimetableListDispatch = dispatch_by_method(
    {"get": timetable.TimetableListView, "post": timetable.TimetableCreateView}
)
CourseDetailDispatch = dispatch_by_method(
    {
        "get": courses.CourseDetailView,
        "put": courses.CourseUpdateView,
        "patch": courses.CourseUpdateView,
        "delete": courses.CourseDestroyView,
    }
)
FaqDetailDispatch = dispatch_by_method(
    {
        "get": faqs.FaqDetailView,
        "put": faqs.FaqUpdateView,
        "patch": faqs.FaqUpdateView,
        "delete": faqs.FaqDestroyView,
    }
)
TimetableDetailDispatch = dispatch_by_method(
    {
        "get": timetable.TimetableDetailView,
        "put": timetable.TimetableUpdateView,
        "patch": timetable.TimetableUpdateView,
        "delete": timetable.TimetableDestroyView,
    }
)

urlpatterns = [
    path("courses/", CourseListDispatch.as_view(), name="course-list"),
    path("courses/<uuid:pk>/", CourseDetailDispatch.as_view(), name="course-detail"),
    path("faqs/", FaqListDispatch.as_view(), name="faq-list"),
    path("faqs/<uuid:pk>/", FaqDetailDispatch.as_view(), name="faq-detail"),
    path("timetable/", TimetableListDispatch.as_view(), name="timetable-list"),
    path(
        "timetable/<uuid:pk>/", TimetableDetailDispatch.as_view(), name="timetable-detail"
    ),
]

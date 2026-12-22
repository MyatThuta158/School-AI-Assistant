"""Catalog routes, mounted under /api/v1/ by config/urls.py."""

from django.urls import path
from rest_framework.routers import DefaultRouter

from catalog.api.chat import ChatView
from catalog.api.courses import CourseViewSet
from catalog.api.faqs import FaqViewSet
from catalog.api.timetable import ClassTimetableViewSet

router = DefaultRouter()
router.register("courses", CourseViewSet, basename="course")
router.register("faqs", FaqViewSet, basename="faq")
router.register("timetable", ClassTimetableViewSet, basename="timetable")

urlpatterns = [
    path("chat/", ChatView.as_view(), name="chat"),
    *router.urls,
]

"""Catalog routes, mounted under /api/v1/ by config/urls.py."""

from rest_framework.routers import DefaultRouter

from catalog.api.courses import CourseViewSet
from catalog.api.faqs import FaqViewSet
from catalog.api.timetable import ClassTimetableViewSet

router = DefaultRouter()
router.register("courses", CourseViewSet, basename="course")
router.register("faqs", FaqViewSet, basename="faq")
router.register("timetable", ClassTimetableViewSet, basename="timetable")

urlpatterns = [*router.urls]

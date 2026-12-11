"""Catalog routes, mounted under /api/v1/ by config/urls.py."""

from rest_framework.routers import DefaultRouter

from catalog import views

router = DefaultRouter()
router.register("courses", views.CourseViewSet, basename="course")
router.register("faqs", views.FaqViewSet, basename="faq")
router.register("timetable", views.ClassTimetableViewSet, basename="timetable")

urlpatterns = router.urls

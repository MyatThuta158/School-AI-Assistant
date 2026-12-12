"""API and schema tests for the catalog app.

Run with `python manage.py test catalog`.
"""

from datetime import UTC, datetime

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from catalog.models import ClassTimetable, Course, Faq


def slot(day, hour=9):
    return datetime(2026, 3, day, hour, tzinfo=UTC)


class CatalogAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.course = Course.objects.create(
            course_name="Mathematics", course_fees=1200, course_type="Core"
        )
        self.staff = User.objects.create_user(
            username="staff", password="x", is_staff=True
        )

    def test_public_can_list_courses(self):
        response = self.client.get("/api/v1/courses/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

    def test_anonymous_cannot_create_a_course(self):
        response = self.client.post(
            "/api/v1/courses/",
            {"course_name": "Art", "course_fees": "10.00", "course_type": "Elective"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Course.objects.filter(course_name="Art").exists())

    def test_authenticated_non_staff_cannot_create_a_course(self):
        student = User.objects.create_user(username="student", password="x")
        self.client.force_authenticate(student)
        response = self.client.post(
            "/api/v1/courses/",
            {"course_name": "Art", "course_fees": "10.00", "course_type": "Elective"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_staff_can_create_a_course(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/v1/courses/",
            {"course_name": "Art", "course_fees": "10.00", "course_type": "Elective"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_negative_fees_are_rejected(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/v1/courses/",
            {"course_name": "Art", "course_fees": "-1.00", "course_type": "Elective"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("course_fees", response.json())

    def test_date_to_includes_the_named_day(self):
        """Regression: `date_to` used to exclude the whole final day."""
        ClassTimetable.objects.create(
            course=self.course,
            class_timetable_date=slot(30),
            class_timetable_from="09:00",
            class_timetable_to="10:00",
            class_timetable_max_student=10,
        )
        ClassTimetable.objects.create(
            course=self.course,
            class_timetable_date=slot(31),
            class_timetable_from="09:00",
            class_timetable_to="10:00",
            class_timetable_max_student=10,
        )
        response = self.client.get(
            f"/api/v1/timetable/?date_from=2026-03-01&date_to=2026-03-31&course={self.course.pk}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 2)

    def test_date_from_excludes_earlier_days(self):
        ClassTimetable.objects.create(
            course=self.course,
            class_timetable_date=slot(1),
            class_timetable_from="09:00",
            class_timetable_to="10:00",
            class_timetable_max_student=10,
        )
        ClassTimetable.objects.create(
            course=self.course,
            class_timetable_date=slot(2),
            class_timetable_from="09:00",
            class_timetable_to="10:00",
            class_timetable_max_student=10,
        )
        response = self.client.get("/api/v1/timetable/?date_from=2026-03-02")
        self.assertEqual(response.json()["count"], 1)

    def test_start_time_must_precede_end_time(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/v1/timetable/",
            {
                "course": str(self.course.pk),
                "class_timetable_date": "2026-04-01T00:00:00Z",
                "class_timetable_from": "11:00",
                "class_timetable_to": "10:00",
                "class_timetable_max_student": 5,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_duplicate_slot_is_rejected(self):
        payload = {
            "course": str(self.course.pk),
            "class_timetable_date": "2026-04-02T00:00:00Z",
            "class_timetable_from": "09:00",
            "class_timetable_to": "10:00",
            "class_timetable_max_student": 5,
        }
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post("/api/v1/timetable/", payload, format="json").status_code, 201)
        self.assertEqual(self.client.post("/api/v1/timetable/", payload, format="json").status_code, 400)

    def test_deleting_a_course_cascades_to_children(self):
        Faq.objects.create(course=self.course, faq_question="Q", faq_answer="A")
        ClassTimetable.objects.create(
            course=self.course,
            class_timetable_date=slot(5),
            class_timetable_from="09:00",
            class_timetable_to="10:00",
            class_timetable_max_student=10,
        )
        self.client.force_authenticate(self.staff)
        response = self.client.delete(f"/api/v1/courses/{self.course.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(Faq.objects.count(), 0)
        self.assertEqual(ClassTimetable.objects.count(), 0)

    def test_malformed_course_filter_is_a_400(self):
        response = self.client.get("/api/v1/faqs/?course=not-a-uuid")
        self.assertEqual(response.status_code, 400)


class ExplicitViewContractTests(TestCase):
    """Behaviour work item 003 got from ModelViewSet for free.

    Each test here pins something the hand-written views in catalog/api/ must now
    provide themselves, so a regression is caught by name rather than by luck.
    """

    def setUp(self):
        self.client = APIClient()
        self.course = Course.objects.create(
            course_name="Mathematics", course_fees=1200, course_type="Core"
        )
        self.staff = User.objects.create_user(username="staff", password="x", is_staff=True)

    def test_unknown_uuid_is_404_not_500(self):
        response = self.client.get("/api/v1/courses/00000000-0000-0000-0000-000000000000/")
        self.assertEqual(response.status_code, 404)

    def test_malformed_path_uuid_is_404(self):
        response = self.client.get("/api/v1/courses/not-a-uuid/")
        self.assertEqual(response.status_code, 404)

    def test_unsupported_method_is_405(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(f"/api/v1/courses/{self.course.pk}/", {}, format="json")
        self.assertEqual(response.status_code, 405)

    def test_patch_updates_only_the_field_sent(self):
        self.client.force_authenticate(self.staff)
        response = self.client.patch(
            f"/api/v1/courses/{self.course.pk}/", {"course_name": "Pure Maths"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual(self.course.course_name, "Pure Maths")
        self.assertEqual(self.course.course_type, "Core")

    def test_put_with_missing_field_is_rejected(self):
        self.client.force_authenticate(self.staff)
        response = self.client.put(
            f"/api/v1/courses/{self.course.pk}/", {"course_name": "Only Name"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_non_staff_cannot_delete(self):
        response = self.client.delete(f"/api/v1/courses/{self.course.pk}/")
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())

    def test_bad_ordering_field_is_a_400(self):
        response = self.client.get("/api/v1/courses/?ordering=password")
        self.assertEqual(response.status_code, 400)

    def test_ordering_descending_works(self):
        Course.objects.create(course_name="Art", course_fees=10, course_type="Elective")
        response = self.client.get("/api/v1/courses/?ordering=-course_fees")
        names = [row["course_name"] for row in response.json()["results"]]
        self.assertEqual(names, ["Mathematics", "Art"])

    def test_listing_keeps_pagination_envelope(self):
        body = self.client.get("/api/v1/courses/").json()
        self.assertEqual(set(body), {"count", "next", "previous", "results"})

    def test_listing_has_stable_default_order(self):
        """Without an explicit ordering, pages could shuffle between requests."""
        Course.objects.create(course_name="Art", course_fees=10, course_type="Elective")
        names = [r["course_name"] for r in self.client.get("/api/v1/courses/").json()["results"]]
        self.assertEqual(names, sorted(names))

    def test_faq_and_timetable_detail_routes_resolve(self):
        faq = Faq.objects.create(course=self.course, faq_question="Q", faq_answer="A")
        entry = ClassTimetable.objects.create(
            course=self.course,
            class_timetable_date=datetime(2026, 3, 5, 9, tzinfo=UTC),
            class_timetable_from="09:00",
            class_timetable_to="10:00",
            class_timetable_max_student=10,
        )
        self.assertEqual(self.client.get(f"/api/v1/faqs/{faq.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/timetable/{entry.pk}/").status_code, 200)

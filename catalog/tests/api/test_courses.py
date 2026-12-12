"""Tests for /api/v1/courses/."""

import uuid
from decimal import Decimal

from catalog.models import Course, Faq
from catalog.tests import CatalogAPITestCase


class CourseListTests(CatalogAPITestCase):
    def test_list_is_public_and_paginated(self):
        response = self.client.get("/api/v1/courses/")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {"count", "next", "previous", "results"})
        self.assertEqual(body["count"], 1)

    def test_list_is_ordered_by_name(self):
        Course.objects.create(course_name="Art", course_fees=300, course_type="Elective")
        names = [r["course_name"] for r in self.client.get("/api/v1/courses/").json()["results"]]
        self.assertEqual(names, ["Art", "Mathematics"])

    def test_search_matches_only_matching_rows(self):
        Course.objects.create(course_name="Art", course_fees=300, course_type="Elective")
        body = self.client.get("/api/v1/courses/?search=math").json()
        self.assertEqual([r["course_name"] for r in body["results"]], ["Mathematics"])

    def test_search_with_no_match_returns_nothing(self):
        body = self.client.get("/api/v1/courses/?search=zzzznomatch").json()
        self.assertEqual(body["count"], 0)

    def test_ordering_is_honoured(self):
        Course.objects.create(course_name="Art", course_fees=300, course_type="Elective")
        body = self.client.get("/api/v1/courses/?ordering=-course_fees").json()
        # DRF renders Decimal as a string, so compare numerically.
        fees = [Decimal(r["course_fees"]) for r in body["results"]]
        self.assertEqual(fees, sorted(fees, reverse=True))


class CourseRetrieveTests(CatalogAPITestCase):
    def test_retrieve(self):
        response = self.client.get(f"/api/v1/courses/{self.course.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["course_id"], str(self.course.pk))

    def test_unknown_uuid_is_404(self):
        response = self.client.get(f"/api/v1/courses/{uuid.uuid4()}/")
        self.assertEqual(response.status_code, 404)


class CourseCreateTests(CatalogAPITestCase):
    payload = {
        "course_name": "Art",
        "course_fees": "10.00",
        "course_type": "Elective",
    }

    def test_anonymous_cannot_create(self):
        response = self.client.post("/api/v1/courses/", self.payload, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Course.objects.filter(course_name="Art").exists())

    def test_authenticated_non_staff_cannot_create(self):
        self.client.force_authenticate(self.student)
        response = self.client.post("/api/v1/courses/", self.payload, format="json")
        self.assertEqual(response.status_code, 403)

    def test_staff_can_create(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post("/api/v1/courses/", self.payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertTrue(Course.objects.filter(course_name="Art").exists())

    def test_negative_fees_are_rejected(self):
        self.client.force_authenticate(self.staff)
        payload = {**self.payload, "course_fees": "-1.00"}
        response = self.client.post("/api/v1/courses/", payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("course_fees", response.json())


class CourseUpdateTests(CatalogAPITestCase):
    def test_put_replaces(self):
        self.client.force_authenticate(self.staff)
        response = self.client.put(
            f"/api/v1/courses/{self.course.pk}/",
            {"course_name": "Pure Maths", "course_fees": "1500.00", "course_type": "Core"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual(self.course.course_name, "Pure Maths")

    def test_put_with_missing_field_is_400(self):
        self.client.force_authenticate(self.staff)
        response = self.client.put(
            f"/api/v1/courses/{self.course.pk}/", {"course_name": "Only"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_patch_updates_one_field(self):
        self.client.force_authenticate(self.staff)
        response = self.client.patch(
            f"/api/v1/courses/{self.course.pk}/", {"course_name": "Pure Maths"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual(self.course.course_name, "Pure Maths")
        self.assertEqual(self.course.course_type, "Core")


class CourseDestroyTests(CatalogAPITestCase):
    def test_staff_can_delete_and_children_cascade(self):
        Faq.objects.create(course=self.course, faq_question="Q", faq_answer="A")
        self.make_entry()
        self.client.force_authenticate(self.staff)
        response = self.client.delete(f"/api/v1/courses/{self.course.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(Faq.objects.count(), 0)
        self.assertEqual(Course.objects.count(), 0)

    def test_non_staff_cannot_delete(self):
        response = self.client.delete(f"/api/v1/courses/{self.course.pk}/")
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())

    def test_unknown_uuid_is_404(self):
        self.client.force_authenticate(self.staff)
        response = self.client.delete(f"/api/v1/courses/{uuid.uuid4()}/")
        self.assertEqual(response.status_code, 404)

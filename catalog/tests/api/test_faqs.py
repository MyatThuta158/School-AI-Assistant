"""Tests for /api/v1/faqs/."""

import uuid

from catalog.models import Course, Faq
from catalog.tests import CatalogAPITestCase


class FaqListTests(CatalogAPITestCase):
    def setUp(self):
        super().setUp()
        self.other = Course.objects.create(
            course_name="Art", course_fees=300, course_type="Elective"
        )
        Faq.objects.create(course=self.course, faq_question="Refund policy?", faq_answer="Two weeks.")
        Faq.objects.create(course=self.other, faq_question="Kit required?", faq_answer="Yes.")

    def test_list_is_public(self):
        response = self.client.get("/api/v1/faqs/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 2)

    def test_list_includes_course_name(self):
        names = {r["course_name"] for r in self.client.get("/api/v1/faqs/").json()["results"]}
        self.assertEqual(names, {"Mathematics", "Art"})

    def test_search_matches_only_matching_rows(self):
        body = self.client.get("/api/v1/faqs/?search=refund").json()
        self.assertEqual(body["count"], 1)
        self.assertEqual(body["results"][0]["faq_question"], "Refund policy?")

    def test_list_query_count_is_constant(self):
        """select_related means N FAQs cost the same queries as one."""
        with self.assertNumQueries(2):
            self.client.get("/api/v1/faqs/")
        for i in range(5):
            Faq.objects.create(course=self.other, faq_question=f"Q{i}", faq_answer="A")
        with self.assertNumQueries(2):
            self.client.get("/api/v1/faqs/")


class FaqDetailTests(CatalogAPITestCase):
    def setUp(self):
        super().setUp()
        self.faq = Faq.objects.create(
            course=self.course, faq_question="Refund policy?", faq_answer="Two weeks."
        )

    def test_retrieve(self):
        response = self.client.get(f"/api/v1/faqs/{self.faq.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["faq_question"], "Refund policy?")

    def test_unknown_uuid_is_404(self):
        self.assertEqual(self.client.get(f"/api/v1/faqs/{uuid.uuid4()}/").status_code, 404)

    def test_staff_can_create(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/v1/faqs/",
            {"course": str(self.course.pk), "faq_question": "Kit?", "faq_answer": "Yes."},
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_anonymous_cannot_create(self):
        response = self.client.post(
            "/api/v1/faqs/",
            {"course": str(self.course.pk), "faq_question": "Kit?", "faq_answer": "Yes."},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_put_and_patch(self):
        self.client.force_authenticate(self.staff)
        put = self.client.put(
            f"/api/v1/faqs/{self.faq.pk}/",
            {
                "course": str(self.course.pk),
                "faq_question": "Refunds?",
                "faq_answer": "Four weeks.",
            },
            format="json",
        )
        self.assertEqual(put.status_code, 200)
        patch = self.client.patch(
            f"/api/v1/faqs/{self.faq.pk}/", {"faq_answer": "One week."}, format="json"
        )
        self.assertEqual(patch.status_code, 200)
        self.faq.refresh_from_db()
        self.assertEqual(self.faq.faq_question, "Refunds?")
        self.assertEqual(self.faq.faq_answer, "One week.")

    def test_destroy(self):
        self.client.force_authenticate(self.staff)
        response = self.client.delete(f"/api/v1/faqs/{self.faq.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(Faq.objects.count(), 0)

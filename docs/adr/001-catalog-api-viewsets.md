# ADR 001 — Catalog API uses one DRF ViewSet per resource

- **Status:** Accepted
- **Date:** 2026-12-11
- **Work item:** 004

## Context

The `catalog` app exposes CRUD for three models — `Course`, `Faq` and `ClassTimetable` — under
`/api/v1/`.

An earlier revision of this app used a *per-action* layout: one `APIView` class per HTTP verb
(`CourseListView`, `CourseCreateView`, `CourseDetailView`, `CourseUpdateView`,
`CourseDestroyView`, …), 15 classes in total across `catalog/api/<resource>/<action>.py`, plus a
shared `BaseResourceView` and a `dispatch_by_method` helper to map verbs onto those classes.

That layout had two costs that outweighed its granularity:

1. **Routing could not be written directly.** A Django URL pattern resolves to exactly one view.
   `GET /courses/` and `POST /courses/` therefore needed a dispatcher class that re-implemented
   what `APIView.dispatch()` already does. Writing two `path()` entries for one URL does not
   work either: the resolver takes the first match and the second view is unreachable (this
   produced a real `405` during development).
2. **`BaseResourceView` rewrote DRF.** Object lookup and 404s, pagination, search, ordering and
   permission wiring were all re-implemented by hand (~200 lines) to obtain behaviour that
   `GenericAPIView` and `ModelViewSet` provide and maintain upstream.

It also diverged from how Django projects are normally organised: the app is the feature slice,
and a ViewSet is the conventional unit for one resource inside it.

## Decision

The catalog API exposes **one `ModelViewSet` subclass per resource**, in
`catalog/api/{courses,faqs,timetable}.py`, registered on a `DefaultRouter` in
`catalog/api/urls.py`. Views are limited to `serializer_class`, `get_queryset()` and the
`perform_create` / `perform_update` hooks.

`get_queryset()` supplies the two things a ViewSet would otherwise leave implicit:

- **`select_related("course")`** for FAQ and timetable lists, so the serialized `course_name`
  does not cause one query per row.
- **An explicit `order_by(...)`**, because pagination is only well-defined over an ordered
  queryset. Ordering lives in `get_queryset()` rather than `Meta.ordering` to avoid a
  migration.

`ClassTimetableViewSet` additionally turns a racing `IntegrityError` on `uq_timetable_slot`
into a `400` inside a `transaction.atomic()` savepoint, so a concurrent duplicate does not
surface as a `500`.

## Alternatives considered

- **Per-action view classes (the previous layout).** Best case for isolating a single verb, but
  requires a hand-written dispatcher and duplicates DRF. Rejected: cost exceeded the benefit
  for plain CRUD.
- **DRF generic views, `ListCreateAPIView` + `RetrieveUpdateDestroyAPIView` per resource.** Two
  named view classes per resource, no dispatcher, all framework behaviour retained. A
  reasonable choice; rejected here only because a ViewSet expresses "one resource" as one class
  and keeps `urls.py` to three `register()` calls.
- **Keeping `BaseResourceView` and reducing the 15 classes to 3 ViewSets.** Preserves the
  query-param filters that the ViewSet version does not carry (`?course_type=`, `?course=`,
  `?date_from=`/`?date_to=`, `?ordering=` validation). Rejected for this change; see below.

## Consequences

- Endpoint URLs are unchanged in shape: `courses/`, `courses/<uuid>/` and the FAQ and timetable
  equivalents. `reverse("course-list")`, `reverse("course-detail", args=[pk])` and the
  `faq-*` / `timetable-*` equivalents resolve.
- Router-generated page: `/api/v1/` now renders a browsable API root again.
- **Query parameters.** `?search=` and `?ordering=` work through `DEFAULT_FILTER_BACKENDS`.
  Both filters read their allowlist from the view, so each ViewSet declares `search_fields` /
  `ordering_fields` — without them the filters are wired in but match nothing, which is a
  silent failure worth a test (`test_search_matches_only_matching_rows`).
- **Known reduction.** `CourseViewSet`, `FaqViewSet` and `ClassTimetableViewSet` no longer
  implement the resource-specific query-parameter filters the previous views provided
  (`?course_type=`, `?course=`, `?date_from=`, `?date_to=`) or `ordering_error()`'s `400` for
  an unknown ordering field. Restoring them means overriding `get_queryset()` in the relevant
  ViewSet; that is a follow-up change, not part of this ADR. `docs/testcases/catalog-api.md`
  TC-002, TC-003, TC-011 and TC-013 cover those filters and currently fail.
- Tests live in `catalog/tests/api/`, one module per resource, sharing fixtures from
  `catalog/tests/__init__.py`.

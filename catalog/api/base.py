"""Shared plumbing for the catalog API's hand-written views.

Every endpoint is a plain ``APIView`` subclass whose verbs are written out in project code.
The mechanics those views would otherwise each repeat -- object lookup, pagination, search,
ordering and permission wiring -- are written once here instead of six times.

Nothing in this module knows about a specific resource.
"""

import uuid
from datetime import date, datetime, time, timedelta

from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.permissions import IsStaffOrReadOnly


class BaseResourceView(APIView):
    """Explicit CRUD plumbing shared by every catalog resource view.

    Subclasses supply ``queryset`` (and optionally ``search_fields`` /
    ``ordering_fields``) and implement one HTTP verb each. They never override
    ``get_object``, ``paginated_response`` or ``filter_queryset``.

    ``permission_classes`` is declared on the base so that a subclass which forgets to
    set it cannot silently open writes: reads stay public, writes require staff.
    """

    queryset = None
    serializer_class = None
    permission_classes = [IsStaffOrReadOnly]

    #: Columns matched by ``?search=``. Empty disables searching.
    search_fields = []
    #: Columns accepted by ``?ordering=`` (``-`` prefix for descending). Empty disables ordering.
    ordering_fields = []
    #: Applied to every listing when no valid ``?ordering=`` is given. Required for stable
    #: pagination: without it SQL Server returns rows in an arbitrary order between pages.
    ordering = []

    def get_queryset(self):
        """Rows this view operates on. Override to add query-parameter filters."""
        if self.queryset is None:
            raise NotImplementedError(f"{type(self).__name__} must define `queryset`.")
        return self.queryset.all()

    def get_serializer(self, instance=None, **kwargs):
        """Build the resource serializer. Doesn't touch ``self`` state, so it is reusable."""
        if self.serializer_class is None:
            raise NotImplementedError(
                f"{type(self).__name__} must define `serializer_class`."
            )
        if instance is not None:
            kwargs["instance"] = instance
        return self.serializer_class(**kwargs)

    def get_object(self, pk):
        """Fetch one row by primary key, or raise DRF's ``NotFound`` (404).

        Written out rather than using ``get_object_or_404`` so the lookup is visible.
        Raises ``rest_framework.exceptions.NotFound``, not Django's ``Http404``, so DRF's
        exception handler renders the usual ``{"detail": "Not found."}`` body.
        """
        try:
            return self.get_queryset().get(pk=pk)
        except self.queryset.model.DoesNotExist as exc:
            raise NotFound() from exc

    def filter_queryset(self, queryset):
        """Apply ``?search=`` and ``?ordering=`` when the view enables them.

        Both are DRF's own filters, invoked explicitly rather than through
        ``filter_backends``. They handle the ``-`` descending prefix and reject an unknown
        ordering field with a 400 instead of a 500.
        """
        filters = []
        if self.search_fields:
            filters.append(SearchFilter())
        if self.ordering_fields:
            filters.append(OrderingFilter())

        for backend in filters:
            backend.request = self.request
            backend.args = ()
            backend.kwargs = {}
            backend.search_fields = list(self.search_fields)
            backend.ordering_fields = list(self.ordering_fields)
            default = list(self.ordering)
            # OrderingFilter reads the default from the view, not the backend.
            backend.get_default_ordering = lambda view: default
            queryset = backend.filter_queryset(self.request, queryset, self)
        return queryset

    def ordering_error(self, queryset):
        """Reject ``?ordering=`` values outside ``ordering_fields`` with a 400.

        ``OrderingFilter`` only *drops* unknown fields (silently falling back to the default
        order) and reaches for ``view.ordering_fields`` -- which it reads as ``None`` here
        because these views are not ``GenericAPIView``s. That is not acceptable in an API:
        a typo such as ``?ordering=course_nam`` must not look like it worked.
        """
        if not self.ordering_fields:
            return None
        raw = self.request.query_params.get("ordering")
        if not raw:
            return None
        for term in (part.strip() for part in raw.split(",")):
            name = term[1:] if term.startswith("-") else term
            if name not in self.ordering_fields:
                raise ValidationError(
                    {"ordering": f"Invalid field. Choose from: {', '.join(self.ordering_fields)}."}
                )
        return None

    def paginated_response(self, queryset, **serializer_kwargs):
        """Render a page of ``queryset`` as ``{"count", "next", "previous", "results"}``.

        Raises ``NotFound`` for a page past the end, matching DRF's pagination behaviour.
        """
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(queryset, self.request, view=self)
        if page is None:
            return Response(self.get_serializer(queryset, many=True).data)
        serializer = self.get_serializer(page, many=True, **serializer_kwargs)
        return paginator.get_paginated_response(serializer.data)

    def listing(self, queryset):
        """The full read path for a collection: filter, then paginate."""
        self.ordering_error(queryset)
        return self.paginated_response(self.filter_queryset(queryset))


def dispatch_by_method(handlers):
    """Build an ``APIView`` that delegates each HTTP verb to its own view class.

    Lets routing keep one URL per resource detail path while each verb still lives in a
    class of its own::

        dispatch_by_method({"get": DetailView, "put": UpdateView, "delete": DeleteView})

    A method with no entry gets DRF's standard ``405 Method Not Allowed``.
    """
    unknown = set(handlers) - set(APIView.http_method_names)
    if unknown:
        raise ValueError(f"Not HTTP methods: {sorted(unknown)}")

    def _handler(http_method):
        def _dispatch(self, request, *args, **kwargs):
            # `request` is already an initialized DRF Request here. The delegated view needs
            # the underlying Django HttpRequest so that it can run its own dispatch:
            # authentication, permissions, throttles and finalize_response all belong to it.
            view = handlers[http_method]()
            view.kwargs = kwargs
            view.format_kwarg = getattr(self, "format_kwarg", None)
            django_request = getattr(request, "_request", request)
            return view.dispatch(django_request, *args, **kwargs)

        return _dispatch

    attrs = {name: _handler(name) for name in handlers}
    return type("DispatchedView", (APIView,), attrs)


def uuid_param(params, name):
    """Parse a UUID query parameter, turning a malformed value into a 400."""
    value = params.get(name)
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ValidationError({name: "Expected a UUID."}) from exc


def parse_day(value, param):
    """Parse an ISO date query parameter into an aware datetime at midnight."""
    if not value:
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError({param: "Expected an ISO date, e.g. 2026-03-01."}) from exc
    return timezone.make_aware(datetime.combine(day, time.min))


def day_ceiling(value):
    """Exclusive upper bound covering the whole named day (inclusive ``date_to``)."""
    return value + timedelta(days=1)


__all__ = [
    "BaseResourceView",
    "dispatch_by_method",
    "uuid_param",
    "parse_day",
    "day_ceiling",
]

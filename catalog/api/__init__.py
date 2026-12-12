"""Hand-written API views for the catalog app.

Layout: one package per resource, one module per operation, one class per HTTP verb.
Sharing across resources lives in ``catalog.api.base``.

    base.py          BaseResourceView + dispatch_by_method + query-param helpers
    courses/         list, create, detail, update, delete
    faqs/            list, create, detail, update, delete
    timetable/       list, create, detail, update, delete
"""

from catalog.api.base import BaseResourceView

__all__ = ["BaseResourceView"]

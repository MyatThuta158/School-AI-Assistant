"""Root URL configuration.

The project is an API: clients talk to /api/v1/. The Django admin stays mounted because it
is the quickest way to inspect and seed data during development.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("catalog.urls")),
]

"""Permissions for the catalog API."""

from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsStaffOrReadOnly(BasePermission):
    """Anyone may read the catalog; only staff accounts may change it.

    `IsAuthenticatedOrReadOnly` was too broad: it let any student account rewrite or
    delete courses, fees and timetables. Writes are an administrative action in this
    domain, so `is_staff` is the minimum gate.
    """

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        return bool(user and user.is_authenticated and user.is_staff)

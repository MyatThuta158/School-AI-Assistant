"""FAQ endpoints: one class per HTTP verb, one module per operation."""

from catalog.api.faqs.create import FaqCreateView
from catalog.api.faqs.delete import FaqDestroyView
from catalog.api.faqs.detail import FaqDetailView
from catalog.api.faqs.list import FaqListView
from catalog.api.faqs.update import FaqUpdateView

__all__ = [
    "FaqListView",
    "FaqCreateView",
    "FaqDetailView",
    "FaqUpdateView",
    "FaqDestroyView",
]

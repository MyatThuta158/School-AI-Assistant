"""Settings for the automated test suite: deterministic embeddings, no network.

``config.settings`` still owns every other setting; this module only forces the fake
embedding provider, so no test downloads a model or calls an embeddings API. ``manage.py``
selects it automatically for the ``test`` subcommand.
"""

from config.settings import *
from config.settings import EMBEDDINGS

EMBEDDINGS = {**EMBEDDINGS, "PROVIDER": "fake"}

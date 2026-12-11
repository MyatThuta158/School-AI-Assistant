import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Application user.

    A UUID primary key keeps identities non-guessable and lets the key be generated
    before insert. `uuid7` is time-ordered, so rows append to the SQL Server clustered
    index instead of scattering across pages the way random `uuid4` keys do.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)

    # Restated because Django does not put abstract parents' Meta options into migration
    # state; without them every makemigrations invents a spurious AlterModelOptions.
    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"

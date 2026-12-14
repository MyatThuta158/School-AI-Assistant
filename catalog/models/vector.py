"""A ``VectorField`` for SQL Server's native ``VECTOR(n)`` type.

mssql-django 2.0.0 ships no vector field, so the catalog tables carried their ``embedding``
column as raw DDL *outside* the model state. That made the ORM blind to the column: every
vector write needed a second ``UPDATE`` by hand. This field puts the column back into the
model, so ``create``/``save``/``bulk_create``/the admin all write it in the same statement
as the rest of the row, inside the same transaction.

What SQL Server requires (all verified against this database, not assumed):

* the type is ``vector(n)`` -- ``n`` is part of the type, so ``db_type()`` returns e.g.
  ``vector(384)``;
* literals are JSON arrays of floats. pyodbc binds a long Python string as ``ntext``, and
  SQL Server rejects ``ntext -> vector``, so values are bound through the double cast
  ``CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR(n))``;
* the driver hands back the vector's bytes, not a string, so values are decoded in Python
  (``from_db_value``) rather than converted in SQL Server;
* ``ALTER COLUMN`` cannot change ``n``, and ``NOT NULL`` cannot be added to a populated table,
  so the columns stay nullable.
"""

import json

from django.db import models


class VectorField(models.Field):
    """A fixed-dimension float vector stored as SQL Server ``VECTOR(dim)``."""

    def __init__(self, dim: int, *args, **kwargs) -> None:
        if not isinstance(dim, int) or isinstance(dim, bool) or dim <= 0:
            raise ValueError(
                f"VectorField dimension must be a positive int, got {dim!r}."
            )
        self.dim = dim
        super().__init__(*args, **kwargs)

    def db_type(self, connection) -> str:
        return f"vector({self.dim})"

    def get_placeholder(self, value, compiler, connection):
        # pyodbc binds a long Python str as ntext, and SQL Server will not convert ntext to
        # vector; the cast to nvarchar(max) fixes that and is harmless for every driver.
        return f"CAST(CAST(%s AS NVARCHAR(MAX)) AS VECTOR({self.dim}))"

    def get_db_converters(self, connection):
        # Applied to every read -- values(), values_list(), annotations included -- so the
        # driver's bytes never reach the caller undecoded.
        return [*super().get_db_converters(connection), self.from_db_value]

    def get_db_prep_value(self, value, connection, prepared=False):
        if value is None:
            return None
        values = list(value)
        if len(values) != self.dim:
            raise ValueError(
                f"Expected a {self.dim}-float vector, got {len(values)} values."
            )
        # Shortest float repr: 1.2 stays "1.2", and the JSON stays compact on the wire.
        text = json.dumps([float(component) for component in values])
        # Unwrap any pyodbc wrapper (e.g. the Microsoft.ACE driver's) for a plain nvarchar
        # parameter. A plain str is deliberately returned *without* a cast: pyodbc binds it
        # as nvarchar(max) on its own, and driving the `python` backend through SQL Server's
        # `nvarchar`-aware parameter handling would re-encode it as non-ASCII bytes.
        if connection.vendor != "microsoft":  # pragma: no cover - non-mssql backends
            return text
        return text

    def from_db_value(self, value, expression, connection):
        """Decode the driver's ``varbinary`` -- a literal vector is ASCII JSON text."""
        if value is None:
            return None
        if type(value) is str:
            return [float(component) for component in json.loads(value)]
        if isinstance(value, (bytes, bytearray, memoryview)):
            value = bytes(value).decode("ascii")
            return [float(component) for component in json.loads(value)]
        return value

    def value_to_string(self, obj):
        return self.get_prep_value(self.value_from_object(obj))

    @property
    def description(self) -> str:
        return f"Vector({self.dim})"

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        kwargs["dim"] = self.dim
        return name, path, args, kwargs

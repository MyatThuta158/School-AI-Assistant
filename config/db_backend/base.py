"""SQL Server backend with native `uniqueidentifier` support for UUIDField.

mssql-django 2.0.0 hardcodes ``UUIDField -> char(32)`` and sets
``has_native_uuid_field = False``. SQL Server has a native 16-byte ``uniqueidentifier``
type, which is smaller, indexable the same way, and readable in SSMS — so this project
subclasses the backend rather than fighting it from migrations.

Three adjustments are needed together:

* ``data_types`` — CREATE TABLE / ALTER COLUMN emit ``uniqueidentifier``.
* ``has_native_uuid_field`` — Django passes the ``uuid.UUID`` object to the driver instead
  of formatting a 32-character hex string.
* ``convert_uuidfield_value`` — pyodbc already returns ``uuid.UUID`` for
  ``uniqueidentifier`` columns; the parent does ``uuid.UUID(value)`` unconditionally, which
  raises on a UUID instance. Pass through what is already converted.

Point ``ENGINE`` at ``config.db_backend`` to use this.
"""

import uuid

from mssql.base import DatabaseWrapper as MSSQLDatabaseWrapper
from mssql.features import DatabaseFeatures as MSSQLDatabaseFeatures
from mssql.operations import DatabaseOperations as MSSQLDatabaseOperations


class DatabaseFeatures(MSSQLDatabaseFeatures):
    has_native_uuid_field = True


class DatabaseOperations(MSSQLDatabaseOperations):
    def convert_uuidfield_value(self, value, expression, connection):
        if value is None or isinstance(value, uuid.UUID):
            return value
        return uuid.UUID(value)


class DatabaseWrapper(MSSQLDatabaseWrapper):
    data_types = {
        **MSSQLDatabaseWrapper.data_types,
        "UUIDField": "uniqueidentifier",
    }
    features_class = DatabaseFeatures
    ops_class = DatabaseOperations

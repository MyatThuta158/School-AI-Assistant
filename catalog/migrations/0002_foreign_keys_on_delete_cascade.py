"""Rebuild the catalog foreign keys with ON DELETE CASCADE.

mssql-django 2.0.0 sets `supports_on_delete_db_cascade = False`, so Django emits FK
constraints with no delete action (the first migrate produced `NO_ACTION`). SQL Server
supports the action perfectly well; the flag exists for Django 6.1's `DB_CASCADE` model
feature, not for the ORM's own `on_delete` pushdown. Without this, every course delete costs
Django a SELECT plus one DELETE per child row and is not atomic across the two tables.

The operation is backend-scoped: it drops and recreates only the two catalog FKs, on SQL
Server only, and is a no-op everywhere else.
"""

from django.db import migrations

CATALOG_FKS = [
    # (table, column, target table, constraint name)
    ("FAQ", "course_id", "Course", "FAQ_course_id_472b1d37_fk_Course_course_id"),
    (
        "Class_Timetable",
        "course_id",
        "Course",
        "Class_Timetable_course_id_b81d0cbf_fk_Course_course_id",
    ),
]


class ForeignKeysToCascade(migrations.operations.base.Operation):
    reduces_to_sql = False
    reversible = True

    def state_forwards(self, app_label, state):
        pass

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        from mssql.schema import DatabaseSchemaEditor

        if not issubclass(schema_editor.__class__, DatabaseSchemaEditor):
            return
        quote = schema_editor.quote_name
        for table, column, target, name in CATALOG_FKS:
            schema_editor.execute(f"ALTER TABLE {quote(table)} DROP CONSTRAINT {quote(name)}")
            schema_editor.execute(
                f"ALTER TABLE {quote(table)} ADD CONSTRAINT {quote(name)} "
                f"FOREIGN KEY ({quote(column)}) REFERENCES {quote(target)} ({quote(column)}) "
                f"ON DELETE CASCADE"
            )

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        from mssql.schema import DatabaseSchemaEditor

        if not issubclass(schema_editor.__class__, DatabaseSchemaEditor):
            return
        quote = schema_editor.quote_name
        for table, column, target, name in CATALOG_FKS:
            schema_editor.execute(f"ALTER TABLE {quote(table)} DROP CONSTRAINT {quote(name)}")
            schema_editor.execute(
                f"ALTER TABLE {quote(table)} ADD CONSTRAINT {quote(name)} "
                f"FOREIGN KEY ({quote(column)}) REFERENCES {quote(target)} ({quote(column)})"
            )

    def describe(self):
        return "Rebuild catalog foreign keys with ON DELETE CASCADE (SQL Server)"


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]

    operations = [
        ForeignKeysToCascade(),
    ]

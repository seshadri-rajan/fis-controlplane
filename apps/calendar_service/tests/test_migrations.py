"""The migration must produce exactly the schema the models describe.

Without this, `create_all` in development and Alembic in deployment drift apart silently.
"""

from io import StringIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from calendar_service.config.settings import get_settings
from calendar_service.infra.database.management import (
    ManagedCalendar,
    ManagedDate,
    ManagementAudit,
    ManagementBase,
)
from calendar_service.infra.database.session import get_engine
from sqlalchemy import create_engine, delete, inspect, insert, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateTable

SERVICE_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = SERVICE_ROOT / "alembic.ini"
SCRIPT_LOCATION = SERVICE_ROOT / "src" / "calendar_service" / "infra" / "database" / "migrations"


def test_migration_head_matches_models(tmp_path, monkeypatch):
    database = tmp_path / "migrated.db"
    monkeypatch.setenv("CALENDAR_DB_BACKEND", "sqlite")
    monkeypatch.setenv("CALENDAR_DB_NAME", database.as_posix())
    monkeypatch.setenv("CALENDAR_DB_SCHEMA", "MixedSchema")
    get_settings.cache_clear()

    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(SCRIPT_LOCATION))
    try:
        command.upgrade(config, "head")
        engine = create_engine(f"sqlite:///{database}")
        try:
            inspector = inspect(engine)
            migrated = set(inspector.get_table_names()) - {"alembic_version"}
            assert migrated == set(ManagementBase.metadata.tables)

            for table in sorted(migrated):
                migrated_columns = {c["name"] for c in inspector.get_columns(table)}
                model_columns = {c.name for c in ManagementBase.metadata.tables[table].columns}
                assert migrated_columns == model_columns, table
            assert inspector.get_pk_constraint("calendar_date")["constrained_columns"] == [
                "calendar_id", "calendar_date"
            ]
        finally:
            engine.dispose()
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize("schema", ["controlplane", "MixedSchema", "select"])
def test_postgresql_migration_uses_configured_schema(tmp_path, monkeypatch, schema):
    monkeypatch.chdir(tmp_path)
    for key, value in {
        "BACKEND": "postgresql",
        "NAME": "calendar",
        "HOST": "localhost",
        "PORT": "5432",
        "USER": "test-user",
        "PASSWORD": "test-password",
        "SCHEMA": schema,
    }.items():
        monkeypatch.setenv(f"CALENDAR_DB_{key}", value)
    get_settings.cache_clear()
    output = StringIO()
    config = Config(str(ALEMBIC_INI), output_buffer=output)
    config.set_main_option("script_location", str(SCRIPT_LOCATION))
    quoted = postgresql.dialect().identifier_preparer.quote(schema)
    try:
        command.upgrade(config, "head", sql=True)
        sql = output.getvalue()
        for table in ("calendar", "calendar_date", "audit_log", "alembic_version"):
            assert f"CREATE TABLE {quoted}.{table}" in sql
        assert f"REFERENCES {quoted}.calendar (calendar_id)" in sql
        assert f"INSERT INTO {quoted}.alembic_version" in sql

        output.seek(0)
        output.truncate()
        command.downgrade(config, "20261118_management:base", sql=True)
        sql = output.getvalue()
        for table in ("calendar", "calendar_date", "audit_log"):
            assert f"DROP TABLE {quoted}.{table}" in sql
        assert f"DELETE FROM {quoted}.alembic_version" in sql
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize("backend", ["postgresql", "sqlite"])
def test_engine_translates_table_schema_only_for_postgresql(tmp_path, monkeypatch, backend):
    monkeypatch.chdir(tmp_path)
    for key, value in {
        "BACKEND": backend,
        "NAME": "calendar",
        "HOST": "localhost",
        "PORT": "5432",
        "USER": "test-user",
        "PASSWORD": "test-password",
        "SCHEMA": "MixedSchema",
    }.items():
        monkeypatch.setenv(f"CALENDAR_DB_{key}", value)
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        engine = get_engine()
        options = engine.get_execution_options()
        if backend == "postgresql":
            assert options["schema_translate_map"] == {None: "MixedSchema"}
            statements = (
                (select(ManagedCalendar), 'FROM "MixedSchema".calendar'),
                (insert(ManagementAudit), 'INSERT INTO "MixedSchema".audit_log'),
                (delete(ManagedDate), 'DELETE FROM "MixedSchema".calendar_date'),
                (CreateTable(ManagedDate.__table__), 'REFERENCES "MixedSchema".calendar'),
            )
            for statement, expected in statements:
                compiled = statement.compile(
                    dialect=postgresql.dialect(),
                    schema_translate_map=options["schema_translate_map"],
                    render_schema_translate=True,
                )
                assert expected in str(compiled)
        else:
            assert "schema_translate_map" not in options
    finally:
        get_engine.cache_clear()
        get_settings.cache_clear()


def test_migration_reads_settings_with_encoded_password(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key, value in {
        "BACKEND": "postgresql",
        "NAME": "calendar",
        "HOST": "localhost",
        "PORT": "5432",
        "USER": "test-user",
        "PASSWORD": "test@:/% value",
    }.items():
        monkeypatch.setenv(f"CALENDAR_DB_{key}", value)
    get_settings.cache_clear()
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(SCRIPT_LOCATION))
    try:
        command.upgrade(config, "head", sql=True)
        assert make_url(config.get_main_option("sqlalchemy.url")).password == "test@:/% value"
    finally:
        get_settings.cache_clear()

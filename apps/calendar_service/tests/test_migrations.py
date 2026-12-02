"""The migration must produce exactly the schema the models describe.

Without this, `create_all` in development and Alembic in deployment drift apart silently.
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from calendar_service.config.settings import get_settings
from calendar_service.infra.database.management import ManagementBase
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

SERVICE_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = SERVICE_ROOT / "alembic.ini"
SCRIPT_LOCATION = SERVICE_ROOT / "src" / "calendar_service" / "infra" / "database" / "migrations"


def test_migration_head_matches_models(tmp_path, monkeypatch):
    database = tmp_path / "migrated.db"
    monkeypatch.setenv("CALENDAR_DB_BACKEND", "sqlite")
    monkeypatch.setenv("CALENDAR_DB_NAME", database.as_posix())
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

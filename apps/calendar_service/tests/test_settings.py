import pytest
from calendar_service.config.settings import Settings
from pydantic import ValidationError
from sqlalchemy.engine import make_url


@pytest.fixture
def clean_database_environment(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in (
        "BACKEND", "NAME", "HOST", "PORT", "USER", "PASSWORD", "SCHEMA", "RUN_DATES_FUNCTION"
    ):
        monkeypatch.delenv(f"CALENDAR_DB_{name}", raising=False)


def test_postgresql_url_preserves_special_characters(clean_database_environment, monkeypatch):
    values = {
        "BACKEND": "postgresql",
        "NAME": "calendar/name",
        "HOST": "localhost",
        "PORT": "5432",
        "USER": "test@user",
        "PASSWORD": "test@:/% value",
    }
    for name, value in values.items():
        monkeypatch.setenv(f"CALENDAR_DB_{name}", value)

    settings = Settings()
    url = settings.db_url
    decoded = make_url(url.render_as_string(hide_password=False))
    assert decoded.drivername == "postgresql+asyncpg"
    assert decoded.username == values["USER"]
    assert decoded.password == values["PASSWORD"]
    assert decoded.database == values["NAME"]
    assert values["PASSWORD"] not in repr(settings)
    assert values["PASSWORD"] not in str(url)


@pytest.mark.parametrize("missing", ["NAME", "HOST", "PORT", "USER", "PASSWORD"])
@pytest.mark.parametrize("empty", [False, True])
def test_postgresql_requires_each_connection_setting(
    clean_database_environment, monkeypatch, missing, empty
):
    values = {
        "BACKEND": "postgresql",
        "NAME": "calendar",
        "HOST": "localhost",
        "PORT": "5432",
        "USER": "test-user",
        "PASSWORD": "test-password",
    }
    for name, value in values.items():
        if name != missing or empty:
            monkeypatch.setenv(f"CALENDAR_DB_{name}", "" if name == missing else value)
    with pytest.raises(ValidationError):
        Settings()


def test_sqlite_uses_local_file_and_environment_overrides_dotenv(
    clean_database_environment, tmp_path, monkeypatch
):
    (tmp_path / ".env").write_text(
        "CALENDAR_DB_BACKEND=sqlite\nCALENDAR_DB_NAME=from-file.db\n", encoding="utf-8"
    )
    assert Settings().db_url.database == "from-file.db"
    monkeypatch.setenv("CALENDAR_DB_NAME", "from-environment.db")
    url = Settings().db_url
    assert url.drivername == "sqlite+aiosqlite"
    assert url.database == "from-environment.db"


@pytest.mark.parametrize("setting", ["SCHEMA", "RUN_DATES_FUNCTION"])
@pytest.mark.parametrize("value", ["", "public.function", 'name"; SELECT 1;--', "a" * 64])
def test_date_lookup_rejects_invalid_identifiers(
    clean_database_environment, monkeypatch, setting, value
):
    monkeypatch.setenv("CALENDAR_DB_BACKEND", "sqlite")
    monkeypatch.setenv("CALENDAR_DB_NAME", ":memory:")
    monkeypatch.setenv(f"CALENDAR_DB_{setting}", value)
    with pytest.raises(ValidationError):
        Settings()


def test_date_lookup_settings_load_from_dotenv_and_allow_environment_overrides(
    clean_database_environment, tmp_path, monkeypatch
):
    (tmp_path / ".env").write_text(
        "CALENDAR_DB_BACKEND=sqlite\nCALENDAR_DB_NAME=:memory:\n"
        "CALENDAR_DB_SCHEMA=calendar_api\nCALENDAR_DB_RUN_DATES_FUNCTION=fetch_dates\n",
        encoding="utf-8",
    )
    settings = Settings()
    assert (settings.db_schema, settings.db_run_dates_function) == ("calendar_api", "fetch_dates")
    monkeypatch.setenv("CALENDAR_DB_SCHEMA", "other_schema")
    monkeypatch.setenv("CALENDAR_DB_RUN_DATES_FUNCTION", "other_function")
    settings = Settings()
    assert (settings.db_schema, settings.db_run_dates_function) == (
        "other_schema", "other_function"
    )

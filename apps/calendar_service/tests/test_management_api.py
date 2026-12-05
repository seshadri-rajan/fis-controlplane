from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from threading import get_ident
from unittest.mock import AsyncMock, MagicMock
from zipfile import ZipFile

import httpx
import jwt
import pytest
from calendar_service.api.v1 import upload as calendar_upload
from calendar_service.config.settings import Settings, get_settings
from calendar_service.infra.database.management import ManagedCalendarRepository
from calendar_service.infra.database.session import get_engine, get_session_factory
from calendar_service.main import app
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine, text
from sqlalchemy.dialects import postgresql

BASE = "/v1/calendars"
ISSUER = "https://identity.example.test"
AUDIENCE = "calendar-api"
UPLOAD_YEAR = datetime.now(UTC).year + 1
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "calendar.db"
    monkeypatch.setenv("CALENDAR_DB_BACKEND", "sqlite")
    monkeypatch.setenv("CALENDAR_DB_NAME", path.as_posix())
    monkeypatch.setenv("CALENDAR_AUTO_CREATE_SCHEMA", "true")
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    yield path
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()


@pytest.fixture
def client(db_path, monkeypatch):
    monkeypatch.setenv("CALENDAR_AUTH_ENABLED", "false")
    monkeypatch.setenv("CALENDAR_UPLOAD_MAX_BYTES", "5242880")
    with TestClient(app) as client:
        yield client


def test_calendar_app_does_not_expose_control_plane_routes(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "/v1/calendars" in paths
    assert "/v1/dags" not in paths
    assert "/v1/run-history" not in paths


def create(client, name, *dates):
    return client.post(BASE, json={"calendarName": name, "dates": list(dates)})


def xlsx(*values, header="Calendar date", extra_sheet=False):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append([header])
    for value in values:
        sheet.append(list(value) if isinstance(value, tuple) else [value])
    if extra_sheet:
        workbook.create_sheet("Unexpected")
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def upload(
    client,
    name,
    workbook,
    *,
    create_only=False,
    year=str(UPLOAD_YEAR),
    media_type=XLSX_MEDIA_TYPE,
    filename="calendar.xlsx",
    data_type="application/json",
):
    return client.post(
        f"{BASE}/{name}/upload" + ("?createOnly=true" if create_only else ""),
        files={
            "data": (None, f'{{"year":"{year}"}}', data_type),
            "file": (filename, workbook, media_type),
        },
    )


def test_calendar_lifecycle_and_audit(client, db_path):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/api/ui/calendars").status_code == 404
    assert client.get(BASE).json() == {
        "calendars": [], "page": 1, "pageSize": 20, "totalItems": 0, "totalPages": 0,
    }

    created = create(client, "Test", "2028-01-01", "2027-12-31")
    assert created.status_code == 201
    assert created.headers["Location"] == f"{BASE}/Test"
    initial = created.json()
    assert initial["dates"] == ["2027-12-31", "2028-01-01"]
    assert initial["createdAt"] == initial["updatedAt"]
    assert initial["createdBy"] == "local-development"
    assert create(client, "Test").status_code == 400
    assert create(client, "test").status_code == 201
    assert create(client, "uploadedCalendars").status_code == 400
    assert create(client, "bad name").status_code == 400
    assert create(client, "BadDate", "2027-02-29").status_code == 400
    assert create(client, "LegacyDate", "29-02-2028").status_code == 400
    assert create(client, "Duplicate", "2028-01-01", "2028-01-01").status_code == 400
    assert client.get(f"{BASE}/bad%20name").status_code == 400

    page = client.get(BASE, params={"limit": 1, "offset": 2}).json()
    assert [row["calendarName"] for row in page["calendars"]] == ["test"]
    assert (page["totalItems"], page["totalPages"]) == (2, 2)
    assert client.get(BASE, params={"calendarName": "Tes", "migrated": "false"}).json()[
        "calendars"
    ] == [initial]
    assert client.get(BASE, params={"migrated": "true"}).json()["calendars"] == []
    assert client.get(BASE, params={"offset": 0}).json()["details"][0]["field"] == "offset"

    assert upload(client, "Test", xlsx(f"{UPLOAD_YEAR}-01-01")).status_code == 201
    update = {"calendarName": "Test", "status": "ACTIVE", "dates": ["2028-02-29"]}
    assert client.patch(f"{BASE}/test/update", json=update).status_code == 400
    assert client.patch(f"{BASE}/Absent/update", json=update | {
        "calendarName": "Absent",
    }).status_code == 404
    changed = client.patch(f"{BASE}/Test/update", json=update)
    assert changed.status_code == 200
    assert changed.json()["status"] == "ACTIVE"
    assert changed.json()["dates"] == ["2028-02-29"]
    assert changed.json()["createdAt"] == initial["createdAt"]
    assert changed.json()["updatedAt"] > initial["updatedAt"]
    assert client.get(f"{BASE}/Test").json() == changed.json()

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with engine.connect() as conn:
            assert conn.execute(text("select action from audit_log order by audit_log_id")).scalars(
            ).all() == ["CREATE", "CREATE", "UPLOAD", "UPDATE"]
    finally:
        engine.dispose()


def test_calendar_dates_are_formatted_as_iso(client, monkeypatch):
    async def get_run_dates(self, run_calendar, exclude_calendar):
        assert (run_calendar, exclude_calendar) == ("main", None)
        return [date(2028, 2, 29), date(2027, 12, 31)]

    monkeypatch.setattr(ManagedCalendarRepository, "get_run_dates", get_run_dates)
    response = client.get(f"{BASE}/main/dates")
    assert response.status_code == 200
    assert response.json() == ["2027-12-31", "2028-02-29"]


def test_calendar_dates_sqlite_handles_exclusions_and_missing_calendars(client):
    assert create(client, "main", "2028-02-29", "2027-12-31").status_code == 201
    assert create(client, "exclude", "2028-02-29", "2029-01-01").status_code == 201
    assert create(client, "empty").status_code == 201

    path = f"{BASE}/main/dates"
    assert client.get(path).json() == ["2027-12-31", "2028-02-29"]
    assert client.get(path, params={"excludeCalendar": "exclude"}).json() == ["2027-12-31"]
    assert client.get(path, params={"excludeCalendar": "main"}).json() == []
    assert client.get(f"{BASE}/empty/dates").json() == []
    assert client.get(f"{BASE}/missing/dates").status_code == 404
    assert client.get(path, params={"excludeCalendar": "missing"}).status_code == 404
    missing_exclusion = client.get(f"{BASE}/empty/dates", params={"excludeCalendar": "missing"})
    assert missing_exclusion.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("schema", "function"),
    [("controlplane", "get_run_dates"), ("calendar_api", "fetch_dates"), ("MixedSchema", "select")],
)
@pytest.mark.parametrize("exclude_calendar", [None, "excluded"])
async def test_calendar_dates_postgresql_uses_database_function(
    monkeypatch, schema, function, exclude_calendar
):
    settings = Settings(
        db_backend="sqlite", db_name=":memory:",
        db_schema=schema, db_run_dates_function=function,
    )
    monkeypatch.setattr(
        "calendar_service.infra.database.management.get_settings", lambda: settings
    )
    session = MagicMock()
    session.get_bind.return_value.dialect = postgresql.dialect()
    session.scalars = AsyncMock(return_value=[date(2028, 2, 29)])
    repository = ManagedCalendarRepository(session)

    assert await repository.get_run_dates("main", exclude_calendar) == [date(2028, 2, 29)]
    statement, parameters = session.scalars.await_args.args
    assert str(statement) == (
        f'SELECT * FROM "{schema}"."{function}"(:run_calendar, :exclude_calendar)'
    )
    assert parameters == {"run_calendar": "main", "exclude_calendar": exclude_calendar}


def test_new_calendar_name_is_alphanumeric_and_limited_to_70(client):
    assert create(client, "A" * 70).status_code == 201
    assert create(client, "B" * 71).status_code == 400
    assert create(client, "calendar_name").status_code == 400


def test_create_calendar_from_upload_is_single_request_and_rejects_existing_name(client):
    created = upload(
        client,
        "FromFile",
        xlsx(f"{UPLOAD_YEAR}-01-01"),
        create_only=True,
    )
    assert created.status_code == 201
    assert created.json()["uploaded"] is True
    assert created.json()["dates"] == [f"{UPLOAD_YEAR}-01-01"]

    conflict = upload(
        client,
        "FromFile",
        xlsx(f"{UPLOAD_YEAR}-01-02"),
        create_only=True,
    )
    assert conflict.status_code == 409
    assert client.get(f"{BASE}/FromFile").json()["dates"] == [f"{UPLOAD_YEAR}-01-01"]


def test_admin_calendar_lifecycle_and_audit(client, db_path):
    assert create(client, "ordinary").status_code == 201
    assert client.post(f"{BASE}/ordinary/deactivate").status_code == 409

    assert upload(client, "managed", xlsx(f"{UPLOAD_YEAR}-01-01")).status_code == 201
    deactivated = client.post(f"{BASE}/managed/deactivate")
    assert deactivated.status_code == 200
    assert deactivated.json()["status"] == "INACTIVE"
    activated = client.post(f"{BASE}/managed/activate")
    assert activated.status_code == 200
    assert activated.json()["status"] == "ACTIVE"

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with engine.connect() as conn:
            assert conn.execute(
                text("select action from audit_log order by audit_log_id")
            ).scalars().all() == ["CREATE", "UPLOAD", "DEACTIVATE", "ACTIVATE"]
    finally:
        engine.dispose()


def test_upload_replace_year_and_exclude_dates(client):
    assert client.get(f"{BASE}/uploadedCalendars").json() == []
    next_year = UPLOAD_YEAR + 1
    assert create(client, "main", f"{UPLOAD_YEAR}-01-02", f"{next_year}-01-01").status_code == 201
    assert upload(
        client, "main", xlsx(f"{UPLOAD_YEAR}-01-31", f"{UPLOAD_YEAR}-01-01")
    ).json()["dates"] == [
        f"{UPLOAD_YEAR}-01-01", f"{UPLOAD_YEAR}-01-31", f"{next_year}-01-01",
    ]
    assert upload(
        client, "exclude", xlsx(f"{UPLOAD_YEAR}-01-31", f"{UPLOAD_YEAR}-01-02")
    ).status_code == 201
    assert client.get(f"{BASE}/uploadedCalendars").json() == [
        {"name": "exclude", "migrated": False}, {"name": "main", "migrated": False},
    ]
    dates_path = f"{BASE}/main/dates"
    assert client.get(dates_path, params={"excludeCalendar": "exclude"}).json() == [
        f"{UPLOAD_YEAR}-01-01", f"{next_year}-01-01",
    ]
    assert client.get(dates_path, params={"excludeCalendar": "absent"}).status_code == 404
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    past_date = yesterday.isoformat()
    invalid_workbooks = (
        xlsx(),
        xlsx(f"{UPLOAD_YEAR}-01-01", header="Run date"),
        xlsx(f"{UPLOAD_YEAR}-01-01", f"{UPLOAD_YEAR}-01-01"),
        xlsx(f"01-01-{UPLOAD_YEAR}"),
        xlsx(f"{UPLOAD_YEAR}-02-30"),
        xlsx(past_date),
        xlsx((f"{UPLOAD_YEAR}-01-01", "extra")),
        xlsx(f"{UPLOAD_YEAR}-01-01", extra_sheet=True),
    )
    for contents in invalid_workbooks:
        assert upload(client, "main", contents).status_code == 400
    assert upload(
        client, "main", xlsx(f"{UPLOAD_YEAR + 2}-01-01"), year=str(UPLOAD_YEAR + 2)
    ).status_code == 400
    assert upload(
        client, "a" * 71, xlsx(f"{UPLOAD_YEAR}-01-01")
    ).status_code == 400
    assert upload(client, "main", b"x" * (5_242_880 + 1)).status_code == 413
    unsupported_file = upload(
        client, "main", xlsx(f"{UPLOAD_YEAR}-01-01"), media_type="application/json"
    )
    assert unsupported_file.status_code == 415
    assert upload(
        client, "main", xlsx(f"{UPLOAD_YEAR}-01-01"), filename="calendar.csv"
    ).status_code == 415
    assert upload(
        client, "main", xlsx(f"{UPLOAD_YEAR}-01-01"), data_type="text/plain"
    ).status_code == 415
    assert client.post(f"{BASE}/main/upload", json={}).status_code == 415
    assert client.get(dates_path).json() == [
        f"{UPLOAD_YEAR}-01-01", f"{UPLOAD_YEAR}-01-31", f"{next_year}-01-01",
    ]


@pytest.mark.parametrize("header", ["Calendar date", "calendar date", "date", "DATE"])
def test_upload_accepts_date_heading_aliases(client, header):
    raw = xlsx(f"{UPLOAD_YEAR}-01-01", header=header)
    verified = client.post(
        f"{BASE}/upload/verify",
        files={
            "data": (None, f'{{"year":"{UPLOAD_YEAR}"}}', "application/json"),
            "file": ("calendar.xlsx", raw, XLSX_MEDIA_TYPE),
        },
    )
    assert verified.status_code == 200
    assert verified.json()["valid"] is True
    saved = upload(client, "HeadingAlias", raw, create_only=True)
    assert saved.status_code == 201
    assert saved.json()["dates"] == [f"{UPLOAD_YEAR}-01-01"]


@pytest.mark.parametrize("damaged_part", [None, "xl/workbook.xml", "xl/worksheets/sheet1.xml"])
def test_malformed_workbooks_return_validation_errors_without_saving(client, damaged_part):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        if damaged_part is None:
            archive.writestr("not-a-workbook.txt", "Not an Excel workbook.")
        else:
            with ZipFile(BytesIO(xlsx(f"{UPLOAD_YEAR}-01-01"))) as original:
                for entry in original.infolist():
                    contents = original.read(entry.filename)
                    if entry.filename == damaged_part:
                        contents = contents.replace(b"</", b"<", 1)
                    archive.writestr(entry, contents)
    raw = output.getvalue()
    verified = client.post(
        f"{BASE}/upload/verify",
        files={
            "data": (None, f'{{"year":"{UPLOAD_YEAR}"}}', "application/json"),
            "file": ("calendar.xlsx", raw, XLSX_MEDIA_TYPE),
        },
    )
    assert verified.status_code == 200
    assert verified.json() == {
        "year": UPLOAD_YEAR,
        "valid": False,
        "items": [],
        "errors": ["The file must be a valid .xlsx workbook."],
    }

    assert create(client, "Preserved", f"{UPLOAD_YEAR}-01-02").status_code == 201
    assert upload(client, "Preserved", raw).status_code == 400
    assert client.get(f"{BASE}/Preserved").json()["dates"] == [f"{UPLOAD_YEAR}-01-02"]
    assert upload(client, "Malformed", raw, create_only=True).status_code == 400
    assert client.get(f"{BASE}/Malformed").status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["verify", "verify_amendment", "upload"])
async def test_workbook_parsing_runs_off_the_event_loop(monkeypatch, flow):
    raw = xlsx(f"{UPLOAD_YEAR}-01-01")
    event_loop_thread = get_ident()
    verify_dates = calendar_upload.verify_dates

    def check_worker_thread(raw, year, *, amend):
        assert get_ident() != event_loop_thread
        assert amend is (flow == "verify_amendment")
        return verify_dates(raw, year, amend=amend)

    monkeypatch.setattr(calendar_upload, "verify_dates", check_worker_thread)
    monkeypatch.setattr(
        calendar_upload, "_read_upload_parts", AsyncMock(return_value=(UPLOAD_YEAR, raw))
    )
    request = MagicMock()
    if flow == "upload":
        assert await calendar_upload.read_upload(request, len(raw)) == (
            UPLOAD_YEAR, [date(UPLOAD_YEAR, 1, 1)],
        )
    else:
        verified = await calendar_upload.verify_upload(
            request, len(raw), amend=flow == "verify_amendment"
        )
        assert verified.valid is True
        assert [item.date for item in verified.items] == [f"{UPLOAD_YEAR}-01-01"]


@pytest.mark.parametrize("extra_value", [None, "unexpected data"])
def test_upload_ignores_empty_formatted_columns_but_rejects_extra_data(client, extra_value):
    workbook = load_workbook(BytesIO(xlsx(f"{UPLOAD_YEAR}-01-01", header="date")))
    sheet = workbook.active
    sheet["B2"].number_format = "yyyy-mm-dd"
    sheet["B2"] = extra_value
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    raw = output.getvalue()
    verified = client.post(
        f"{BASE}/upload/verify",
        files={
            "data": (None, f'{{"year":"{UPLOAD_YEAR}"}}', "application/json"),
            "file": ("calendar.xlsx", raw, XLSX_MEDIA_TYPE),
        },
    )
    assert verified.status_code == 200
    assert verified.json()["valid"] is (extra_value is None)
    saved = upload(client, "EmptyColumns", raw, create_only=True)
    assert saved.status_code == (201 if extra_value is None else 400)
    if extra_value is None:
        assert saved.json()["dates"] == [f"{UPLOAD_YEAR}-01-01"]


@pytest.mark.parametrize("number_format", ["yyyy-mm-dd", "[$-14009]yyyy/mm/dd;@", "m/d/yy"])
def test_upload_normalizes_native_excel_dates_independently_of_display_format(
    client, number_format
):
    workbook = load_workbook(BytesIO(xlsx(datetime(UPLOAD_YEAR, 1, 1))))
    workbook.active["A2"].number_format = number_format
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    raw = output.getvalue()
    verified = client.post(
        f"{BASE}/upload/verify",
        files={
            "data": (None, f'{{"year":"{UPLOAD_YEAR}"}}', "application/json"),
            "file": ("calendar.xlsx", raw, XLSX_MEDIA_TYPE),
        },
    )
    assert verified.status_code == 200
    assert verified.json()["valid"] is True
    assert verified.json()["items"] == [{
        "row": 2,
        "value": f"{UPLOAD_YEAR}-01-01",
        "date": f"{UPLOAD_YEAR}-01-01",
        "valid": True,
        "errors": [],
    }]
    saved = upload(client, "NativeDates", raw, create_only=True)
    assert saved.status_code == 201
    assert saved.json()["dates"] == [f"{UPLOAD_YEAR}-01-01"]


def test_verify_dates_returns_per_row_status_and_errors(client):
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    past_date = yesterday.isoformat()
    response = client.post(
        f"{BASE}/upload/verify",
        files={
            "data": (
                "metadata.json",
                f'{{"year":"{UPLOAD_YEAR}"}}',
                "application/json",
            ),
            "file": (
                "calendar.xlsx",
                xlsx(
                    f"{UPLOAD_YEAR}-01-01",
                    past_date,
                    f"{UPLOAD_YEAR}-Jan-01",
                    f"01-01-{UPLOAD_YEAR}",
                ),
                XLSX_MEDIA_TYPE,
            ),
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["year"] == UPLOAD_YEAR
    assert result["valid"] is False
    assert result["items"][0] == {
        "row": 2,
        "value": f"{UPLOAD_YEAR}-01-01",
        "date": f"{UPLOAD_YEAR}-01-01",
        "valid": True,
        "errors": [],
    }
    assert "Past dates are not allowed." in result["items"][1]["errors"]
    assert "Dates must not contain letters." in result["items"][2]["errors"]
    assert "Date must use the YYYY-MM-DD format." in result["items"][3]["errors"]


def test_exported_workbook_can_be_verified_and_uploaded(client):
    dates = [f"{UPLOAD_YEAR}-01-01", f"{UPLOAD_YEAR}-01-02"]
    assert create(client, "ExportSource", *dates).status_code == 201
    exported = client.get(f"{BASE}/ExportSource/export")
    assert exported.status_code == 200
    verified = client.post(
        f"{BASE}/upload/verify",
        files={
            "data": (None, f'{{"year":"{UPLOAD_YEAR}"}}', "application/json"),
            "file": ("ExportSource.xlsx", exported.content, XLSX_MEDIA_TYPE),
        },
    )
    assert verified.status_code == 200
    assert verified.json()["valid"] is True
    assert [item["date"] for item in verified.json()["items"]] == dates
    uploaded = upload(client, "ExportCopy", exported.content, create_only=True)
    assert uploaded.status_code == 201
    assert uploaded.json()["dates"] == dates


@pytest.mark.parametrize(
    ("count", "error"),
    [
        (0, "The worksheet must contain at least one date."),
        (367, "The worksheet must contain one date column and no more than 366 dates."),
    ],
)
def test_dimensionless_workbooks_preserve_date_count_validation(client, count, error):
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Calendar dates")
    sheet.append(["Calendar date"])
    for offset in range(count):
        sheet.append([(date(UPLOAD_YEAR, 1, 1) + timedelta(days=offset)).isoformat()])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    verified = client.post(
        f"{BASE}/upload/verify",
        files={
            "data": (None, f'{{"year":"{UPLOAD_YEAR}"}}', "application/json"),
            "file": ("export.xlsx", output.getvalue(), XLSX_MEDIA_TYPE),
        },
    )
    assert verified.status_code == 200
    assert verified.json()["valid"] is False
    assert error in verified.json()["errors"]


def test_excel_export_includes_all_dates_as_iso_strings(client):
    dates = [f"{UPLOAD_YEAR}-01-01", f"{UPLOAD_YEAR + 1}-12-31"]
    assert create(client, "Exportable", *dates).status_code == 201

    response = client.get(f"{BASE}/Exportable/export")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(XLSX_MEDIA_TYPE)
    workbook = load_workbook(BytesIO(response.content), read_only=True, data_only=True)
    try:
        rows = list(workbook.active.iter_rows(values_only=True))
    finally:
        workbook.close()
    assert rows == [
        ("Calendar date",),
        (f"{UPLOAD_YEAR}-01-01",),
        (f"{UPLOAD_YEAR + 1}-12-31",),
    ]


def test_starts_without_auth_configuration_by_default(db_path, monkeypatch):
    monkeypatch.chdir(db_path.parent)
    monkeypatch.delenv("CALENDAR_AUTH_ENABLED", raising=False)
    with TestClient(app) as local:
        assert local.post(BASE, json={"calendarName": "local"}).status_code == 201


def test_auth_enabled_without_provider_fails_startup(db_path, monkeypatch):
    monkeypatch.setenv("CALENDAR_AUTH_ENABLED", "true")
    monkeypatch.setenv("CALENDAR_OAUTH_ISSUER", "")
    with pytest.raises(ValueError, match="OAuth requires"), TestClient(app):
        pytest.fail("The application started without OAuth configuration")


def test_jwt_signature_audience_issuer_expiry_and_editor_mapping(db_path, monkeypatch):
    monkeypatch.setenv("CALENDAR_AUTH_ENABLED", "true")
    monkeypatch.setenv("CALENDAR_OAUTH_MODE", "jwt")
    monkeypatch.setenv("CALENDAR_OAUTH_ISSUER", ISSUER)
    monkeypatch.setenv("CALENDAR_OAUTH_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("CALENDAR_OAUTH_JWKS_URL", f"{ISSUER}/jwks")
    monkeypatch.setenv("CALENDAR_OAUTH_ROLE_CLAIM", "realm_access.roles")
    monkeypatch.setenv("CALENDAR_OAUTH_ROLE_MAP", '{"calendar-write":"EDITOR"}')
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda _: {
        "keys": [jwk | {"kid": "test-key", "alg": "RS256"}],
    })

    def headers(signing_key=key, **claims):
        token = jwt.encode(
            {
                "iss": ISSUER, "aud": AUDIENCE, "sub": "client-123",
                "exp": datetime.now(UTC) + timedelta(minutes=5),
            } | claims,
            signing_key, algorithm="RS256", headers={"kid": "test-key"},
        )
        return {"Authorization": f"Bearer {token}"}

    with TestClient(app) as authenticated:
        unauthorized = authenticated.get(BASE)
        assert unauthorized.status_code == 401
        assert unauthorized.headers["WWW-Authenticate"] == 'Bearer realm="calendar-api"'
        assert authenticated.get(BASE, headers=headers()).status_code == 200
        wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        for invalid in (
            headers(aud="other"), headers(iss="https://other.example.test"),
            headers(exp=datetime.now(UTC) - timedelta(seconds=1)), headers(wrong_key),
        ):
            assert authenticated.get(BASE, headers=invalid).status_code == 401
        assert authenticated.post(BASE, json={"calendarName": "denied"}, headers=headers(
            realm_access={"roles": ["EDITOR"]},
        )).status_code == 403
        written = authenticated.post(BASE, json={"calendarName": "allowed"}, headers=headers(
            realm_access={"roles": ["calendar-write"]}, preferred_username="editor-user",
        ))
        assert written.status_code == 201
        assert written.json()["createdBy"] == "editor-user"
        uploaded = authenticated.post(
            f"{BASE}/allowed/upload",
            files={
                "data": (None, f'{{"year":"{UPLOAD_YEAR}"}}', "application/json"),
                "file": (
                    "calendar.xlsx",
                    xlsx(f"{UPLOAD_YEAR}-01-01"),
                    XLSX_MEDIA_TYPE,
                ),
            },
            headers=headers(realm_access={"roles": ["calendar-write"]}),
        )
        assert uploaded.status_code == 201
        amendment = authenticated.patch(
            f"{BASE}/allowed/update",
            json={"calendarName": "allowed", "status": "ACTIVE", "dates": ["2027-01-02"]},
            headers=headers(realm_access={"roles": ["calendar-write"]}),
        )
        assert amendment.status_code == 403
        lifecycle = authenticated.post(
            f"{BASE}/allowed/deactivate",
            headers=headers(realm_access={"roles": ["calendar-write"]}),
        )
        assert lifecycle.status_code == 403


def test_opaque_token_introspection(db_path, monkeypatch):
    monkeypatch.setenv("CALENDAR_AUTH_ENABLED", "true")
    monkeypatch.setenv("CALENDAR_OAUTH_MODE", "introspection")
    monkeypatch.setenv("CALENDAR_OAUTH_ISSUER", ISSUER)
    monkeypatch.setenv("CALENDAR_OAUTH_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("CALENDAR_OAUTH_INTROSPECTION_URL", f"{ISSUER}/introspect")
    monkeypatch.setenv("CALENDAR_OAUTH_CLIENT_ID", "calendar")
    monkeypatch.setenv("CALENDAR_OAUTH_CLIENT_SECRET", "test-only")

    def introspect(url, *, data, auth, timeout):
        assert url == f"{ISSUER}/introspect"
        assert auth == ("calendar", "test-only")
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "active": data["token"] != "inactive",
            "aud": "other" if data["token"] == "wrong-resource" else AUDIENCE,
            "sub": "some-client",
        })

    monkeypatch.setattr(httpx, "post", introspect)
    with TestClient(app) as authenticated:
        for token, status in (("opaque", 200), ("inactive", 401), ("wrong-resource", 401)):
            assert authenticated.get(
                BASE, headers={"Authorization": f"Bearer {token}"},
            ).status_code == status


def test_per_operation_policies_and_amendment_verification(db_path, monkeypatch):
    monkeypatch.setenv("CALENDAR_AUTH_ENABLED", "true")
    monkeypatch.setenv("CALENDAR_OAUTH_ISSUER", ISSUER)
    monkeypatch.setenv("CALENDAR_OAUTH_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("CALENDAR_OAUTH_JWKS_URL", f"{ISSUER}/keys")
    monkeypatch.setenv(
        "CALENDAR_ACCESS_POLICIES",
        '{"list_calendars":["VIEWER"],"create_calendar":"any","activate_calendar":["VIEWER"],'
        '"verify_calendar_upload":"any","verify_amendment_upload":["VIEWER"]}',
    )
    with TestClient(app) as authenticated:
        monkeypatch.setattr(
            app.state.token_verifier, "claims", lambda token: {"sub": token, "roles": [token]}
        )
        for method, path in (
            ("POST", BASE), ("GET", BASE), ("GET", f"{BASE}/uploadedCalendars"),
            ("GET", f"{BASE}/x"), ("PATCH", f"{BASE}/x/update"),
            ("POST", f"{BASE}/x/activate"), ("POST", f"{BASE}/x/deactivate"),
            ("GET", f"{BASE}/x/dates"), ("GET", f"{BASE}/x/export"),
            ("POST", f"{BASE}/upload/verify"), ("POST", f"{BASE}/x/upload"),
        ):
            assert authenticated.request(method, path).status_code == 401
        viewer = {"Authorization": "Bearer VIEWER"}
        editor = {"Authorization": "Bearer EDITOR"}
        assert authenticated.get(BASE).status_code == 401
        assert authenticated.get(BASE, headers=editor).status_code == 403
        assert authenticated.get(BASE, headers=viewer).status_code == 200
        assert authenticated.post(
            BASE, json={"calendarName": "Open"}, headers=viewer
        ).status_code == 201
        assert authenticated.post(f"{BASE}/Absent/activate", headers=viewer).status_code == 404
        assert authenticated.post(f"{BASE}/Absent/activate", headers=editor).status_code == 403
        assert authenticated.post(f"{BASE}/Open/deactivate", headers=editor).status_code == 403
        verify_url = f"{BASE}/upload/verify?amend=true"
        assert authenticated.post(verify_url, headers=editor).status_code == 403
        assert authenticated.post(verify_url, headers=viewer).status_code == 415


def test_disabled_auth_bypasses_access_policy(db_path, monkeypatch):
    monkeypatch.setenv("CALENDAR_AUTH_ENABLED", "false")
    monkeypatch.setenv("CALENDAR_ACCESS_POLICIES", '{"list_calendars":["ADMIN"]}')
    with TestClient(app) as client:
        assert client.get(BASE).status_code == 200


@pytest.mark.parametrize(
    "policy",
    ['{"create_calendar":[]}', '{"create_calendar":["UNKNOWN"]}', '{"create_calenda":"any"}'],
)
def test_invalid_calendar_access_policy_fails_startup(db_path, monkeypatch, policy):
    monkeypatch.setenv("CALENDAR_ACCESS_POLICIES", policy)
    with pytest.raises(ValueError), TestClient(app):
        pytest.fail("The application started with invalid access policies")

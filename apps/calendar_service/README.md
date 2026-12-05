# Calendar service

The backend exposes the calendar operations in
[CalendarManagementSpec.yml](../../CalendarManagementSpec.yml). It stores explicit dates and
records create, upload, amendment, activation, and deactivation actions in the backend audit log.
There is no audit-history endpoint. `/health` is public. There is no backend login, session-cookie
API, or API-key fallback. The web app uses `/v1`; the Airflow client has not been ported.

Metadata and run-history APIs are served by the separate
[Control Plane](../control_plane/README.md).

## Run locally

From the repository root, install dependencies with either `uv sync` or:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Then start the service using the command for your setup:

```powershell
$env:CALENDAR_AUTH_ENABLED = "false"
# For uv:
uv run uvicorn calendar_service.main:app --host 127.0.0.1 --port 8000
# Or, for the pip-installed virtual environment:
.\.venv\Scripts\python.exe -m uvicorn calendar_service.main:app --host 127.0.0.1 --port 8000
```

Open [interactive API docs](http://127.0.0.1:8000/docs). The default SQLite database is
`calendar.db`. The app creates the date-only schema automatically in development. Auth-off
mode permits **all** reads and writes and records `local-development` as the actor. Never
expose this mode to untrusted clients.

The service reads `.env` from the process working directory. When starting from the repository
root, copy `.env.example` to `.env` for local settings. Environment variables override `.env`.
Set `CALENDAR_DB_BACKEND=sqlite` and `CALENDAR_DB_NAME` to a local database path, or select
`postgresql` and supply all of `CALENDAR_DB_NAME`, `CALENDAR_DB_HOST`, `CALENDAR_DB_PORT`,
`CALENDAR_DB_USER`, and `CALENDAR_DB_PASSWORD`. The application constructs the connection URL;
`CALENDAR_DB_URL` is not used. Settings are cached for the process, so restart after changing
them. Do not commit `.env` or place database credentials in command-line arguments.

In Kubernetes, supply the PostgreSQL settings from an existing Secret, for example in the
container specification:

```yaml
env:
  - name: CALENDAR_DB_BACKEND
    value: "postgresql"
  - name: CALENDAR_DB_HOST
    valueFrom:
      secretKeyRef:
        name: calendar-database
        key: host
  - name: CALENDAR_DB_PORT
    value: "5432"
  - name: CALENDAR_DB_NAME
    valueFrom:
      secretKeyRef:
        name: calendar-database
        key: database
  - name: CALENDAR_DB_USER
    valueFrom:
      secretKeyRef:
        name: calendar-database
        key: username
  - name: CALENDAR_DB_PASSWORD
    valueFrom:
      secretKeyRef:
        name: calendar-database
        key: password
  - name: CALENDAR_AUTO_CREATE_SCHEMA
    value: "false"
  - name: CALENDAR_AUTH_ENABLED
    value: "true"
```

Create the referenced Secret separately. Configure the required OAuth settings before starting
with authentication enabled.

Calendar date lookups use stored dates directly with SQLite, including optional exclusions.
With PostgreSQL they call `controlplane.get_run_dates`, which must be supplied by the database.
Configure its schema and function name in `.env` with `CALENDAR_DB_SCHEMA` (default
`controlplane`) and `CALENDAR_DB_RUN_DATES_FUNCTION` (default `get_run_dates`). Environment
variables override `.env`. These settings affect only this function call, not the schema used
for the calendar tables. Each name must be an ASCII SQL identifier (a letter or underscore
followed by letters, digits, or underscores), at most 63 characters.
Names are quoted and case-sensitive; calendar names remain bound query parameters.
The function must already exist and accept the run calendar name and an optional exclusion
calendar name, returning dates. Changing these settings does not create database objects.
Restart the service after changing them.

For deployment, configure a **fresh** PostgreSQL database using the settings above and set
`CALENDAR_AUTO_CREATE_SCHEMA=false`. From `apps\calendar_service`, run `uv run alembic upgrade head`
before starting the API. Alembic creates the layout in
[CalendarManagementSchema.sql](../../CalendarManagementSchema.sql); don't apply both.
The prototype rule-generation and bootstrap jobs use a different schema and must not be pointed
at the management database.
The legacy local identity service has been removed. Bootstrap seeds reference data only;
it no longer accepts `--admin-user` or `--admin-email` or creates users and passwords.
API authentication uses the external OAuth provider, not a local user database.

## Enable OAuth

Auth defaults to disabled for local development. Before deployment, set
`CALENDAR_AUTH_ENABLED=true` and configure the provider below. With auth enabled, startup fails
if required provider settings are missing. Clients obtain an **access token** from the provider
and send `Authorization: Bearer <token>`. Configure the provider to issue tokens for this API,
not ID tokens for a client application.

| Setting | Purpose |
|---|---|
| `CALENDAR_OAUTH_ISSUER` | Exact issuer identifier from the authorization server. |
| `CALENDAR_OAUTH_AUDIENCE` | This API's expected audience. For Keycloak, add it with an audience mapper if needed. |
| `CALENDAR_OAUTH_JWKS_URL` | HTTPS `jwks_uri` from provider metadata, for JWT mode. |
| `CALENDAR_OAUTH_ALGORITHM` | Expected asymmetric signing algorithm. Defaults to `RS256`. |
| `CALENDAR_OAUTH_ROLE_CLAIM` | Claim path containing a role or array. E.g. `realm_access.roles` for Keycloak realm roles, or `groups` for Okta if included in the access token. |
| `CALENDAR_OAUTH_ROLE_MAP` | JSON mapping of provider values to app roles. E.g. `{"Calendar Editors":"EDITOR","Calendar Admins":"ADMIN"}`. |
| `CALENDAR_OAUTH_USERNAME_CLAIM` | Audit actor claim; defaults to `preferred_username`, with `sub` as fallback. |

Any valid caller can read. Create and upload require a mapped `EDITOR` or `ADMIN` role.
Amending, activating, and deactivating uploaded or migrated calendars require `ADMIN`.
These are defaults; per-operation policies can override them as described below.
For Okta JWT validation, use a custom authorization server configured for this API,
not the org authorization server's Okta API tokens. Keycloak, Okta, and other compatible
providers use the same settings; no provider SDK is required.

For opaque tokens, set `CALENDAR_OAUTH_MODE=introspection` and configure
`CALENDAR_OAUTH_INTROSPECTION_URL`, `CALENDAR_OAUTH_CLIENT_ID`, and
`CALENDAR_OAUTH_CLIENT_SECRET`. The endpoint must support RFC 7662 with HTTP Basic client
authentication and return `active`, `aud`, and `sub`; include role claims if those tokens
should be allowed to write. Configure a new provider and restart the service to switch.

### Per-operation access policies

`CALENDAR_ACCESS_POLICIES` is a JSON object mapping operation names below to `"any"`
(any validated token) or a non-empty array of mapped roles (`VIEWER`, `EDITOR`, `ADMIN`).
Any listed role grants access; `ADMIN` is not implicitly included unless listed. Omitted
operations retain the defaults below. Unknown operation names, roles, and empty arrays prevent
startup. With `CALENDAR_AUTH_ENABLED=false`, all policies are bypassed for local development.

| Operation | Endpoint | Default |
|---|---|---|
| `create_calendar` | POST `/v1/calendars` | EDITOR, ADMIN |
| `list_calendars` | GET `/v1/calendars` | any |
| `uploaded_calendars` | GET `/v1/calendars/uploadedCalendars` | any |
| `get_calendar` | GET `/v1/calendars/{name}` | any |
| `update_calendar` | PATCH `/v1/calendars/{name}/update` | ADMIN |
| `activate_calendar` | POST `/v1/calendars/{name}/activate` | ADMIN |
| `deactivate_calendar` | POST `/v1/calendars/{name}/deactivate` | ADMIN |
| `get_dates` | GET `/v1/calendars/{name}/dates` | any |
| `export_calendar_dates` | GET `/v1/calendars/{name}/export` | any |
| `verify_calendar_upload` | POST `/v1/calendars/upload/verify` | EDITOR, ADMIN |
| `verify_amendment_upload` | POST `/v1/calendars/upload/verify?amend=true` | ADMIN |
| `upload_calendar` | POST `/v1/calendars/{name}/upload` | EDITOR, ADMIN |

Amendment verification must satisfy both `verify_calendar_upload` and
`verify_amendment_upload`. For example:

```dotenv
CALENDAR_ACCESS_POLICIES='{"list_calendars":["VIEWER","EDITOR","ADMIN"],"create_calendar":["ADMIN"]}'
```

For Microsoft Entra ID, configure an API app registration, issue JWT **access tokens** for it,
and set issuer, audience, and JWKS URL to match the issued token and tenant's discovery metadata.
For v2 tokens, issuer and keys are typically
`https://login.microsoftonline.com/<tenant-id>/v2.0` and
`https://login.microsoftonline.com/<tenant-id>/discovery/v2.0/keys`. Verify the actual token
version and audience: v1 tokens differ, and an ID token is not an API access token. Configure
app roles and map their values, for example
`CALENDAR_OAUTH_ROLE_MAP='{"Calendar.Read":"VIEWER","Calendar.Write":"EDITOR","Calendar.Admin":"ADMIN"}'`.
This checks the `roles` claim, not delegated `scp` scopes. Roles must actually be present in
the access token; no role is needed for an `"any"` policy.

## Upload dates

```powershell
curl.exe -F 'data={"year":"2027"};type=application/json' `
  -F 'file=@calendar.xlsx;type=application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' `
  http://127.0.0.1:8000/v1/calendars/business-calendar/upload
```

Example for auth-off local development. When auth is enabled, include the bearer header.
The `.xlsx` workbook must contain one worksheet, a single `Calendar date` or `date` column
(case-insensitive), and 1–366
dates formatted as `YYYY-MM-DD`. The supplied year must be the current or next year, and every
date must be in that year. The upload replaces that year's dates only. The default file limit is
5 MiB. Empty formatted columns are ignored; additional columns containing values are rejected.
Native Excel date cells are accepted regardless of their display format and normalized to
`YYYY-MM-DD`. Text cells must use `YYYY-MM-DD`.
Exported workbooks can be uploaded again; missing worksheet dimensions are calculated before
validation. Existing date-count, year, and past-date restrictions still apply.
For create-from-file, add `?createOnly=true`; the service creates the calendar and uploads its
dates in one request, and returns a conflict if that name already exists.

Before saving, the UI calls `POST /v1/calendars/upload/verify`. The response reports each row's
original value, normalized date when valid, `valid` flag, and any row errors. The upload endpoint
repeats validation before writing, so a client cannot bypass the checks.
Workbook parsing runs in a worker thread and streams date rows rather than rereading the
worksheet for each cell. Malformed ZIP/XLSX contents, including invalid workbook or worksheet
XML, produce an invalid verification response; the upload endpoint rejects them with HTTP 400
without changing stored dates.

`GET /v1/calendars/{calendar_name}/export` downloads all stored dates as an Excel workbook with
`YYYY-MM-DD` values.

# control_plane

Independent FastAPI backend for DAG and task metadata. The Calendar Service runs
separately. DAG search reads from the configured metadata database function; Airflow
listeners and DAG/task detail queries are not yet connected.

## Run locally

After installing the root `requirements.txt` or running `uv sync`, start both services in separate
terminals from the repository root:

```powershell
$env:CALENDAR_AUTH_ENABLED = "false"
.\.venv\Scripts\python.exe -m uvicorn calendar_service.main:app --host 127.0.0.1 --port 8000
```

```powershell
$env:CONTROL_PLANE_AUTH_ENABLED = "false"
.\.venv\Scripts\python.exe -m uvicorn control_plane.main:app --host 127.0.0.1 --port 8001
```

Control Plane API docs are at <http://127.0.0.1:8001/docs>. The web development server routes
calendar requests to port 8000 and metadata requests to port 8001. Production
deployments must configure their reverse proxy equivalently.

After changing the API, export the schema and regenerate the web types from the repository root:
`.\.venv\Scripts\python.exe apps\control_plane\scripts\export_openapi.py`, then
`npm run generate:control-plane --prefix apps\web`.

## Metadata API

- `GET /v1/dags`
- `GET /v1/{source}/dags/{dag_id}`
- `GET /v1/{source}/dags/{dag_id}/tasks/{task_id}`

Search items are `DagRun` objects, and the repository supplies both the items and their counts.
The search `total_count` includes a `success` count. Embedded DAG task lists include either
`total_records` or the existing `pagination` object; when both are supplied, the counts must match.
Absent count fields are returned as `null`. The UI reports when only some tasks are shown.
For a DAG without a run, `run_id`, `state`, and `logical_date` are `null`; other run fields may
also be `null`. DAG history includes the required spec-defined `criticality` string.
Task details include their run history in the response. DAG details embed the available task list;
the temporary UI shows that list only for its associated run. Detail lookups still return `404`.

`GET /v1/dags` calls
`CONTROL_PLANE_DB_SCHEMA.CONTROL_PLANE_DB_DAG_INFO_FUNCTION` (defaults to
`controlplane.get_dag_info`) with `dag_pattern` and required `date` arguments. Configure
`CONTROL_PLANE_DB_URL` for the metadata database. Function results are mapped to `DagRun`;
`support_group` supplies the business unit, `severity` supplies criticality, and `business_date`
supplies logical date. Task start, end, and derived duration are included for task search results.
Search filters are applied to the returned rows before pagination.

Metadata authentication is disabled by default for local development only. To validate access
tokens, set `CONTROL_PLANE_AUTH_ENABLED=true`, `CONTROL_PLANE_OAUTH_ISSUER`,
`CONTROL_PLANE_OAUTH_AUDIENCE`, and `CONTROL_PLANE_OAUTH_JWKS_URL` (HTTPS). Optionally set
`CONTROL_PLANE_OAUTH_ALGORITHM` (default `RS256`). For opaque tokens, set
`CONTROL_PLANE_OAUTH_MODE=introspection` and configure `CONTROL_PLANE_OAUTH_INTROSPECTION_URL`,
`CONTROL_PLANE_OAUTH_CLIENT_ID`, and `CONTROL_PLANE_OAUTH_CLIENT_SECRET`. Both backends need
compatible provider and audience configuration when sharing tokens. Metadata endpoints default
to allowing any valid token; source-level authorization remains undefined.

`CONTROL_PLANE_OAUTH_ROLE_CLAIM` (default `roles`) and `CONTROL_PLANE_OAUTH_ROLE_MAP`
map provider role values to `VIEWER`, `EDITOR`, or `ADMIN`, using the same format as the
Calendar Service. `CONTROL_PLANE_ACCESS_POLICIES` is a JSON object mapping operations below
to `"any"` or a non-empty list of allowed mapped roles. Omitted operations default to `"any"`;
invalid operation names, roles, and empty lists prevent startup. A listed role is required
exactly: `ADMIN` is not implicitly included. For example:

```dotenv
CONTROL_PLANE_ACCESS_POLICIES='{"search_dags":["VIEWER","EDITOR","ADMIN"],"get_dag_details":["ADMIN"]}'
```

| Operation | Endpoint |
|---|---|
| `search_dags` | GET `/v1/dags` |
| `get_dag_details` | GET `/v1/{source}/dags/{dag_id}` |
| `get_task_details` | GET `/v1/{source}/dags/{dag_id}/tasks/{task_id}` |

When authentication is disabled, all policies are bypassed for local development; `/health`
is always public. These operation policies do not restrict access to individual sources. For
Microsoft Entra ID, use the API access-token issuer, audience and tenant JWKS endpoint, and
map assigned app-role values to the three application roles. These policies check mapped
`roles`, not delegated `scp` scopes; the web login does not yet obtain Entra tokens.

## Layered structure

The active read-only endpoints and temporary repository are in this application:

```
src/control_plane/
├── api/
│   ├── v1/         Versioned metadata routes
│   ├── schemas/    API request and response models
│   └── auth.py     Authentication and authorization
├── config/         Control Plane settings
└── infra/          Metadata service and temporary repository
```

## The decision required before live ingestion is built

**O-13 — ingestion delivery guarantee.** The requirements describe fire-and-forget Airflow
listeners with no queue, outbox, retry or dead-letter path, *and* daily reconciliation is
explicitly out of scope.

Together those mean the central view **cannot be guaranteed accurate**: any dropped event is
permanently and undetectably lost. If anyone downstream treats this dashboard as authoritative,
that is a correctness problem shipped by design.

The fix is cheap at design time — an outbox table or a queue between listener and central database
— and expensive to retrofit. **Decide this before writing the ingestion path**, even though this
app is scheduled to be built last.

## Other open items

- **O-14** The requirements list "REST API needs to be built to expose the metadata" under *Out Of
  Scope*. Appears to be in the wrong section; needs clarification.
- **O-15** Schema-per-BU does not scale past the three BUs in this phase. No cross-BU `dag_id`
  collision handling. Timezone for "run date" undefined.
- **O-16** Airflow version. `dag_tag` and `dag_owner_attributes` are internal Airflow tables with
  no stability guarantee across versions.
- **O-17** Thirty-day retention versus "archival managed by Fidelity" — no owner for the purge job.
- **R-04** Source-level authorization is not yet defined.

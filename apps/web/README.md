# web

React SPA. One application serving both the Calendar Service UI and the Control Plane view.

## Why one app, not two

One build and component library serve both views. The two backend services must independently
validate tokens; a shared UI alone does not provide API authorization.

## Layout

```
src/
├── features/              Vertical slices. Most work happens here.
│   ├── navigation/        Main navbar, route paths (BASE_PATH), calendar sub-tab context
│   ├── home/              Metadata-backed Home dashboard
│   ├── metadata/          Metadata search and detail views
│   ├── calendars/         Create, list, detail, month grid, Calendar section (sub-tabs)
│   └── auth/              Login, password change
├── components/ui/         shadcn/ui primitives. Generated, rarely hand-edited.
├── lib/
│   ├── api/               Client generated from the backend OpenAPI schema
│   └── hooks/
└── routes/                Route definitions only; no business logic
```

Organised by **feature**, not by file type. A change to the calendar editor should touch one
directory, not five.

## Navigation and routes

The UI is meant to be embedded in the Control Plane dashboard, so the navbar mirrors theirs: a dark
gradient bar titled **Control Plane** with three menu items — **Home**, **Metadata**, **Calendar**.
The Calendars / Create sub-tabs exist only inside **Calendar**.

All routes live under one prefix, `BASE_PATH` (`/controlPlane`), defined once in
`src/features/navigation/paths.ts`:

| URL | Page |
|---|---|
| `/controlPlane` | Home |
| `/controlPlane/metadata` | Metadata |
| `/controlPlane/calendar` | redirects to `/controlPlane/calendar/calendars` |
| `/controlPlane/calendar/calendars` | Calendar → Calendars tab |
| `/controlPlane/calendar/create` | Calendar → Create tab |

Older URLs (`/`, `/calendars`, `/create`, `/preview`) and unknown paths redirect to the matching new
URL or to Home. Signing in or out lands on Home.

## Generate the API client, do not hand-write it

Types come from the FastAPI OpenAPI schema. The calendar payloads are nested enough that
hand-maintained types will drift, and drift here means a UI that silently sends the wrong shape.

## Build order

Calendars are created by **uploading a file** (a new calendar, or new dates for an existing or
migrated one) and amended from the Calendars list. There is no rule-based creation: the product
team removed it on 2026-11-06, so there is no rule form, preview or holiday-calendar picker.
`features/calendars/README.md` describes the current flow.

Calendar amendments use the Calendar Service directly; remaining approval requirements are
tracked in the API issue list.

## Stack

Vite, TypeScript, TanStack Query, shadcn/ui (Radix + Tailwind).

## Deployment

Serve the built SPA with a fallback for `/controlPlane` routes and a same-origin reverse proxy to
the Python backend. The backend listens on HTTPS port 8000. Configure backend authentication and
Microsoft Entra sign-in before production; the UI obtains per-API access tokens when sign-in is enabled.

Set `PYTHON_BACKEND_HOST` in a runtime env file to a hostname resolvable from the web container and
matching the backend certificate. The proxy verifies upstream TLS using the system CA bundle by
default. For a private CA, set `PYTHON_BACKEND_CA_FILE` to its path in the container and mount the
CA file read-only. For example, copy `docker.env.example` to `docker.env`, edit the hostname, then
build and run from the repository root:

```powershell
Copy-Item apps/web/docker.env.example apps/web/docker.env
# Edit apps/web/docker.env and set PYTHON_BACKEND_HOST.
docker build -f apps/web/Dockerfile -t fis-web apps/web
docker run --rm --env-file apps/web/docker.env -p 8080:80 fis-web
```

For a private CA, add a read-only mount such as
`--mount "type=bind,source=C:\path\to\backend-ca.crt,target=/etc/nginx/certs/backend-ca.crt,readonly"`
and set `PYTHON_BACKEND_CA_FILE=/etc/nginx/certs/backend-ca.crt` in the env file. The image proxies
`/api`, `/v1`, and `/health` to the backend and serves the SPA for other paths. Vite settings are
embedded at build time; pass `VITE_AUTH_ENABLED=true` and the required public `VITE_ENTRA_*` values
as Docker build arguments when enabling Microsoft sign-in. Do not pass client secrets.

## Running

```powershell
npm install
npm run dev
npm run build
npm run test:metadata
```

The UI always calls the backend APIs. The Vite dev server proxies calendar APIs to
`http://127.0.0.1:8000` and metadata APIs to `http://127.0.0.1:8001`; start both services.
Metadata currently uses an empty temporary repository until a data source is connected.

`VITE_AUTH_ENABLED` is a frontend build-time setting, read from `apps/web/.env` or the process
environment. It defaults to `false` in every environment: the UI bypasses login, displays a
warning, and uses an ADMIN identity. Set it to `true` and restart Vite or rebuild to enable
the login screen. Microsoft Entra sign-in uses MSAL with PKCE and per-API access tokens.
In development the frontend-only demo login remains available; it supplies no backend token.
See [authentication setup](src/features/auth/README.md) for tenant, SPA client, scopes,
role assignments and redirect URI configuration. Only `true` and `false` are accepted.
This setting does not change `CALENDAR_AUTH_ENABLED` or `CONTROL_PLANE_AUTH_ENABLED`. When
either backend enables authentication, it still requires a valid access token.
Production uses Microsoft sign-in only; the demo login never calls `/v1/login`.
Never rely on the UI bypass or frontend role checks to secure production APIs.

Entra registration and deployment configuration are required before real sign-in works.
Application-level user management remains out of scope.

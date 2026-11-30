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
│   ├── home/              Home page (placeholder)
│   ├── metadata/          Metadata search and detail views
│   ├── calendars/         Create, list, detail, month grid, Calendar section (sub-tabs)
│   ├── dag-runs/          Control plane view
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

**Editing an existing calendar is still blocked on S-13** for the four-eyes (approval) flow. The
amend screen applies changes directly against the mocked API until the client confirms what an
approval actually approves.

## Stack

Vite, TypeScript, TanStack Query, shadcn/ui (Radix + Tailwind).

## Deployment

Serve the built SPA and configure a same-origin reverse proxy: route `/v1/dags`, `/v1/task`, and
`/v1/run-history` to the Control Plane and calendar requests to the Calendar Service. Configure
authentication for both backends; do not rely on the local-development login bypass.

## Running

```powershell
npm install
npm run dev
npm run build
npm run test:metadata
```

In development, the navbar's **API mode** selector switches between **Mock** and
**Local backend**. Mock mode uses MSW and the demo login. Local backend mode stops MSW and proxies
calendar APIs to `http://127.0.0.1:8000` and metadata and run-history APIs to
`http://127.0.0.1:8001`. Start both `calendar_service.main:app` and `control_plane.main:app`;
keep authentication disabled with `CALENDAR_AUTH_ENABLED=false` and
`CONTROL_PLANE_AUTH_ENABLED=false`. This mode is local-development only and grants the local UI
an ADMIN identity. Run history is generated demo data; metadata uses an empty temporary repository.
Metadata search uses case-insensitive substring matching, not wildcards. DAG and task details
come from the Control Plane APIs; see API-035 for current contract limitations.

SSO through the Control Plane and AD-group-based Admin/View authorization remain deferred to the
final phase; application-level user management is out of scope.

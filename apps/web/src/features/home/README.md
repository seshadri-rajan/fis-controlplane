# Home dashboard

The landing page: the latest run of every DAG and task, so you can see at a glance what needs attention.

- **Status tiles** count each DAG's latest run by state. Click one to filter the table.
- **Needs attention** lists DAGs that are failing, or that have a task failing or waiting to retry right now.
- **Timeline** places each DAG's latest run on a 3, 12 or 24 hour clock.
- **Latest DAG runs** has one row per DAG with its latest run, a recent-runs strip, and its tasks when expanded.
- **Task finder** answers "which DAGs does this task run in?", because a task name can belong to several DAGs.

`runModel.ts` holds the dashboard rules. A DAG is identified by source and DAG name; the business-unit filter uses the `business_unit` field. Unknown states show as "Other" with the API's own text. DAGs without runs are excluded and counted in a notice.

States are Airflow's: a DAG run is queued, running, success or failed, and a task run can also be scheduled, up for retry, up for reschedule, upstream failed, skipped, deferred, restarting, removed or none. To add one, give it a colour and label in `StatusBadge.tsx` and a place in `ALL_STATES` in `runModel.ts` (worst first).

Home uses `GET /v1/dags` followed by `GET /v1/{source}/dags/{dag_id}` for each DAG with a run, with at most eight detail requests in flight. Data refreshes every 30 seconds. Search supplies the displayed current run; detail history supplies earlier runs, and detail tasks are used only when their DAG and run match. Missing, failed or incomplete detail data is reported; mapped task instances are grouped by name and flagged. The Control Plane metadata repository currently returns empty results until the real data source is connected. The API does not guarantee complete history or task pages, so the page isn't authoritative. Related gaps remain in `req-details/api-spec/API_SPEC_ISSUES.md`, API-029 to API-032 and API-035.

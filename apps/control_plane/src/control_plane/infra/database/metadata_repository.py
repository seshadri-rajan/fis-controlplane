"""Temporary repository for the read-only DAG metadata API."""

from control_plane.api.metadata_schemas import (
    DagDetails,
    DagRun,
    TaskDetails,
    TotalCount,
)


class MetadataRepository:
    """Data access seam for the future Airflow metadata database integration."""

    async def search_dags(
        self,
        *,
        source: str | None,
        dag_id: str | None,
        task_id: str | None,
        business_unit: str | None,
        application_id: str | None,
        dag_run_status: str | None,
        page: int,
        limit: int,
    ) -> tuple[list[DagRun], TotalCount]:
        return [], TotalCount(total_records=0)

    async def get_dag_details(self, *, source: str, dag_id: str) -> DagDetails | None:
        return None

    async def get_task_details(
        self, *, source: str, dag_id: str, task_id: str
    ) -> TaskDetails | None:
        return None

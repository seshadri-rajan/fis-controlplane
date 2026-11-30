"""Application services for the read-only DAG metadata API."""

from control_plane.api.metadata_schemas import (
    DagDetails,
    DagSearchResponse,
    TaskDetails,
)
from control_plane.infra.database.metadata_repository import MetadataRepository


class MetadataService:
    def __init__(self, repository: MetadataRepository) -> None:
        self._repository = repository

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
    ) -> DagSearchResponse:
        items, total_count = await self._repository.search_dags(
            source=source,
            dag_id=dag_id,
            task_id=task_id,
            business_unit=business_unit,
            application_id=application_id,
            dag_run_status=dag_run_status,
            page=page,
            limit=limit,
        )
        return DagSearchResponse(
            items=items,
            total_count=total_count,
        )

    async def get_dag_details(self, *, source: str, dag_id: str) -> DagDetails | None:
        return await self._repository.get_dag_details(source=source, dag_id=dag_id)

    async def get_task_details(
        self, *, source: str, dag_id: str, task_id: str
    ) -> TaskDetails | None:
        return await self._repository.get_task_details(
            source=source,
            dag_id=dag_id,
            task_id=task_id,
        )

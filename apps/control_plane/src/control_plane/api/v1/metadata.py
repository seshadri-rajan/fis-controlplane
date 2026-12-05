"""Read-only DAG and task metadata endpoints."""

from datetime import date as Date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from control_plane.api.auth import AUTH_RESPONSES, get_principal
from control_plane.api.schemas.metadata import (
    DagDetails,
    DagSearchResponse,
    TaskDetails,
)
from control_plane.infra.database.metadata_repository import MetadataRepository
from control_plane.infra.database.session import session_scope
from control_plane.infra.metadata_service import MetadataService

BusinessUnit = Literal["FFIO", "AMT", "LAB"]

router = APIRouter(
    prefix="/v1",
    tags=["DAG metadata"],
    dependencies=[Depends(get_principal)],
    responses=AUTH_RESPONSES,
)


async def get_metadata_repository(
    session: Annotated[AsyncSession, Depends(session_scope)],
) -> MetadataRepository:
    return MetadataRepository(session)


RepositoryDep = Annotated[MetadataRepository, Depends(get_metadata_repository)]


@router.get("/dags", operation_id="searchDags", response_model=DagSearchResponse)
async def search_dags(
    repository: RepositoryDep,
    date: Annotated[Date, Query()],
    dag_pattern: Annotated[str, Query(max_length=250)] = "%",
    task_id: Annotated[str | None, Query(min_length=1, max_length=250)] = None,
    business_unit: BusinessUnit | None = None,
    application_id: Annotated[str | None, Query(min_length=1, max_length=250)] = None,
    dag_run_status: Literal["queued", "running", "success", "failed"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> DagSearchResponse:
    return await MetadataService(repository).search_dags(
        dag_pattern=dag_pattern,
        date=date,
        business_unit=business_unit,
        task_id=task_id,
        application_id=application_id,
        dag_run_status=dag_run_status,
        page=page,
        limit=limit,
    )


@router.get(
    "/{source}/dags/{dag_id}",
    operation_id="getDagDetails",
    response_model=DagDetails,
    responses={404: {"description": "DAG not found."}},
)
async def get_dag_details(
    dag_id: Annotated[str, Path(min_length=1, max_length=250)],
    source: Annotated[str, Path(min_length=1, max_length=128)],
    repository: RepositoryDep,
) -> DagDetails:
    result = await MetadataService(repository).get_dag_details(source=source, dag_id=dag_id)
    if result is None:
        raise HTTPException(404, "DAG not found in the specified source.")
    return result


@router.get(
    "/{source}/dags/{dag_id}/tasks/{task_id}",
    operation_id="getTaskDetails",
    response_model=TaskDetails,
    responses={404: {"description": "Task not found."}},
)
async def get_task_details(
    task_id: Annotated[str, Path(min_length=1, max_length=250)],
    source: Annotated[str, Path(min_length=1, max_length=128)],
    dag_id: Annotated[str, Path(min_length=1, max_length=250)],
    repository: RepositoryDep,
) -> TaskDetails:
    result = await MetadataService(repository).get_task_details(
        source=source,
        dag_id=dag_id,
        task_id=task_id,
    )
    if result is None:
        raise HTTPException(404, "Task not found in the specified source and DAG.")
    return result

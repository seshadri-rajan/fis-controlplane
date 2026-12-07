import asyncio
from datetime import UTC, date, datetime

import pytest
from control_plane.api.schemas.metadata import (
    DagDetails,
    DagHistoryRun,
    DagRun,
    DagRunTasksDetails,
    DependencyReference,
    OperationalMetadata,
    TaskConfiguration,
    TaskDetails,
    TaskRunHistoryItem,
    TotalCount,
)
from control_plane.config.settings import get_settings
from control_plane.infra.database.metadata_repository import MetadataRepository
from control_plane.main import app
from fastapi.testclient import TestClient
from pydantic import ValidationError


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CONTROL_PLANE_AUTH_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_metadata_search_returns_empty_repository_results(client, monkeypatch) -> None:
    async def search_dags(self, **filters):
        assert filters["dag_pattern"] == "parent_dag"
        assert filters["date"] == date(2026, 12, 5)
        return [], TotalCount(total_records=0)

    monkeypatch.setattr(MetadataRepository, "search_dags", search_dags)
    search = client.get(
        "/v1/dags",
        params={
            "dag_pattern": "parent_dag",
            "date": "2026-12-05",
            "business_unit": "FFIO",
            "application_id": "app-1",
            "dag_run_status": "success",
            "page": 2,
            "limit": 5,
        },
    )
    assert search.status_code == 200
    assert search.json() == {
        "items": [],
        "total_count": {
            "total_records": 0,
            "success": 0,
            "failed": 0,
            "in_progress": 0,
            "paused": 0,
            "inactive": 0,
        },
    }


def test_demo_run_history_routes_are_removed(client) -> None:
    assert client.get("/v1/run-history").status_code == 404
    assert client.get("/v1/run-history/demo").status_code == 404
    paths = client.get("/openapi.json").json()["paths"]
    assert "/v1/run-history" not in paths
    assert "/v1/run-history/demo" not in paths


def test_metadata_search_returns_repository_runs_and_counts(client, monkeypatch) -> None:
    async def search_dags(self, **filters):
        assert filters["dag_pattern"] == "parent"
        assert filters["date"] == date(2026, 12, 5)
        return [
            DagRun(
                source="FFIO",
                dag_id="parent",
                criticality="High",
                business_unit="FFIO",
                run_id="run-1",
                state="failed",
                logical_date=datetime(2026, 11, 29, tzinfo=UTC),
                start_date=None,
                end_date=None,
                elapsed_time=None,
                business_date=None,
                next_run=None,
            )
        ], TotalCount(total_records=1, success=1, failed=1)

    monkeypatch.setattr(MetadataRepository, "search_dags", search_dags)
    response = client.get("/v1/dags", params={"dag_pattern": "parent", "date": "2026-12-05"})
    assert response.status_code == 200
    result = response.json()
    assert result["items"][0]["run_id"] == "run-1"
    assert result["items"][0]["criticality"] == "High"
    assert "latest_run" not in result["items"][0]
    assert result["total_count"]["failed"] == 1
    assert result["total_count"]["success"] == 1


def test_metadata_search_returns_dag_without_run(client, monkeypatch) -> None:
    async def search_dags(self, **filters):
        return [
            DagRun(
                source="FFIO",
                dag_id="no-runs",
                criticality="",
                business_unit="FFIO",
                run_id=None,
                state=None,
                logical_date=None,
                start_date=None,
                end_date=None,
                elapsed_time=None,
                business_date=None,
                next_run=None,
            )
        ], TotalCount(total_records=1)

    monkeypatch.setattr(MetadataRepository, "search_dags", search_dags)
    response = client.get("/v1/dags", params={"date": "2026-12-05"})
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["dag_id"] == "no-runs"
    assert item["criticality"] == ""
    assert item["run_id"] is None
    assert item["state"] is None
    assert item["logical_date"] is None


def test_metadata_detail_routes_return_not_found_without_repository_records(client) -> None:
    source_first_dag_response = client.get("/v1/FFIO/dags/parent_dag")
    task_detail_response = client.get("/v1/FFIO/dags/parent_dag/tasks/task-1")

    assert source_first_dag_response.status_code == 404
    assert task_detail_response.status_code == 404


def test_dag_details_return_history_and_dependency_fields(client, monkeypatch) -> None:
    async def get_dag_details(self, *, source, dag_id):
        assert (source, dag_id) == ("FFIO", "parent")
        return DagDetails(
            source=source,
            dag_id=dag_id,
            business_unit=None,
            task_id="task-1",
            task_status="success",
            metadata=OperationalMetadata(
                slo=None, category=None, severity=None, critical_path=None,
                support_group=None, application_id=None, bundel_name=None,
            ),
            upstream=[
                DependencyReference(source=source, dag_id=None, task_ids=[], dags_ids=["other"])
            ],
            history=[
                DagHistoryRun(
                    criticality="High", run_id="run-1", state="success",
                    start_date=None, end_date=None, elapsed_time=None,
                )
            ],
        )

    monkeypatch.setattr(MetadataRepository, "get_dag_details", get_dag_details)
    response = client.get("/v1/FFIO/dags/parent")
    assert response.status_code == 200
    assert response.json()["history"][0]["criticality"] == "High"
    assert response.json()["upstream"][0]["dags_ids"] == ["other"]


@pytest.mark.parametrize(
    "task_count",
    [
        {"total_records": 68},
        {"pagination": {"page": 1, "limit": 20, "total_items": 68, "total_pages": 4}},
    ],
)
def test_dag_details_supports_task_total_or_existing_pagination(
    client, monkeypatch, task_count
) -> None:
    async def get_dag_details(self, *, source, dag_id):
        return DagDetails(
            source=source,
            dag_id=dag_id,
            business_unit="FFIO",
            task_id="task-1",
            task_status="success",
            metadata=OperationalMetadata(
                slo=None, category=None, severity=None, critical_path=None,
                support_group=None, application_id=None, bundel_name=None,
            ),
            tasks=DagRunTasksDetails(
                source=source, dag_id=dag_id, dag_run_id="run-1", items=[], **task_count,
            ),
        )

    monkeypatch.setattr(MetadataRepository, "get_dag_details", get_dag_details)
    response = client.get("/v1/FFIO/dags/parent")
    assert response.status_code == 200
    tasks = response.json()["tasks"]
    for key, value in task_count.items():
        assert tasks[key] == value


@pytest.mark.parametrize(
    "task_count",
    [
        {},
        {"total_records": -1},
        {
            "total_records": 3,
            "pagination": {"page": 1, "limit": 20, "total_items": 2, "total_pages": 1},
        },
    ],
)
def test_dag_task_count_rejects_missing_invalid_or_inconsistent_counts(task_count) -> None:
    with pytest.raises(ValidationError):
        DagRunTasksDetails(
            source="FFIO", dag_id="parent", dag_run_id="run-1", items=[], **task_count,
        )


def test_task_details_include_embedded_run_history(client, monkeypatch) -> None:
    async def get_task_details(self, *, source, dag_id, task_id) -> TaskDetails:
        assert (source, dag_id, task_id) == ("FFIO", "parent_dag", "task-1")
        return TaskDetails(
            source=source,
            task_id=task_id,
            task_status="success",
            configuration=TaskConfiguration(
                command=None,
                profile=None,
                hostname=None,
                task_type=None,
                timeout_seconds=None,
            ),
            history=[
                TaskRunHistoryItem(
                    run_id="run-1",
                    state="success",
                    logical_date=None,
                    start_date=None,
                    end_date=None,
                    elapsed_time="00:00:02.5",
                )
            ],
        )

    monkeypatch.setattr(MetadataRepository, "get_task_details", get_task_details)
    response = client.get("/v1/FFIO/dags/parent_dag/tasks/task-1")

    assert response.status_code == 200
    assert response.json()["history"] == [
        {
            "run_id": "run-1",
            "state": "success",
            "logical_date": None,
            "start_date": None,
            "end_date": None,
            "elapsed_time": "00:00:02.5",
        }
    ]


def test_metadata_openapi_contains_source_and_dag_context_parameters(client) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]

    assert "/v1/dags" in paths
    assert "/v1/{source}/dags/{dag_id}" in paths
    task_path = "/v1/{source}/dags/{dag_id}/tasks/{task_id}"
    assert task_path in paths
    assert "/v1/{source}/dags/{dag_run_id}/tasks/{task_id}" not in paths
    assert "/v1/dags/{dag_id}/details" not in paths
    assert "/v1/task/{task_id}/details" not in paths
    assert "/v1/task/{task_id}/history" not in paths
    parameters = paths[task_path]["get"]["parameters"]
    assert {parameter["name"] for parameter in parameters} == {"source", "dag_id", "task_id"}
    assert all(parameter["in"] == "path" for parameter in parameters)
    assert paths[task_path]["get"]["operationId"] == "getTaskDetails"
    search_parameters = paths["/v1/dags"]["get"]["parameters"]
    search_params = {parameter["name"] for parameter in search_parameters}
    assert {"dag_pattern", "date", "task_id", "business_unit", "application_id"} <= search_params
    assert next(parameter for parameter in search_parameters if parameter["name"] == "date")[
        "required"
    ]
    assert paths["/v1/dags"]["get"]["security"] == [{"bearerAuth": []}]


def test_metadata_search_validates_pagination_and_run_state(client) -> None:
    assert client.get("/v1/dags", params={"page": 0, "date": "2026-12-05"}).status_code == 400
    assert (
        client.get(
            "/v1/dags", params={"dag_run_status": "unknown", "date": "2026-12-05"}
        ).status_code
        == 400
    )


@pytest.mark.parametrize("business_date_column", ["business_date", "busoness_date"])
def test_repository_calls_database_function_and_maps_dag_search_rows(
    business_date_column,
) -> None:
    row = {
        "dag_id": "parent",
        "support_group": "FFIO",
        "severity": "High",
        "task_id": "task-1",
        "task_state": "success",
        "task_start_date": datetime(2026, 12, 5, 1, 0, 1, tzinfo=UTC),
        "task_end_date": datetime(2026, 12, 5, 1, 0, 4, tzinfo=UTC),
        "dag_run_id": "run-1",
        "dag_run_state": "success",
        business_date_column: date(2026, 12, 5),
        "dag_run_start_date": datetime(2026, 12, 5, 1, tzinfo=UTC),
        "dag_run_end_dae": datetime(2026, 12, 5, 1, 0, 5, tzinfo=UTC),
        "next_run": None,
        "application_id": "app-1",
    }

    class Result:
        def mappings(self):
            return self

        def all(self):
            return [row, {**row, "dag_id": "other", "support_group": "AMT"}]

    class Session:
        async def execute(self, statement, params):
            assert "controlplane.get_dag_info(:dag_pattern, :date)" in str(statement)
            assert params == {
                "dag_pattern": "parent%",
                "date": date(2026, 12, 5),
            }
            return Result()

    repository = MetadataRepository(Session())
    items, total_count = asyncio.run(
        repository.search_dags(
            dag_pattern="parent%",
            date=date(2026, 12, 5),
            business_unit="FFIO",
            task_id="TASK-",
            application_id="app-1",
            dag_run_status=None,
            page=1,
            limit=20,
        )
    )

    assert items[0].source == "FFIO"
    assert items[0].business_unit == "FFIO"
    assert items[0].criticality == "High"
    assert items[0].run_id == "run-1"
    assert items[0].logical_date == datetime(2026, 12, 5, tzinfo=UTC)
    assert items[0].elapsed_time == "00:00:05"
    assert items[0].task_elapsed_time == "00:00:03"
    assert total_count.total_records == total_count.success == 1

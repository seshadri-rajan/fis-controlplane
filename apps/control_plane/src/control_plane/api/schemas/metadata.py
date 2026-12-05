"""Transport models for the read-only DAG metadata API."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DagRunState = Literal["queued", "running", "success", "failed"]
BusinessUnit = Literal["FFIO", "AMT", "LAB"]
TaskState = Literal[
    "none",
    "scheduled",
    "queued",
    "running",
    "success",
    "restarting",
    "failed",
    "up_for_retry",
    "up_for_reschedule",
    "upstream_failed",
    "skipped",
    "deferred",
    "removed",
]


class MetadataModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Pagination(MetadataModel):
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=200)
    total_items: int = Field(ge=0)
    total_pages: int = Field(ge=0)


class TotalCount(MetadataModel):
    total_records: int = Field(ge=0)
    success: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    in_progress: int = Field(default=0, ge=0)
    paused: int = Field(default=0, ge=0)
    inactive: int = Field(default=0, ge=0)


class OperationalMetadata(MetadataModel):
    slo: str | None
    category: str | None
    severity: str | None
    critical_path: str | None
    support_group: str | None
    application_id: str | None
    bundel_name: str | None


class DependencyReference(MetadataModel):
    source: str
    dag_id: str | None
    task_ids: list[str]
    dags_ids: list[str] = Field(default_factory=list)


class DagRun(MetadataModel):
    source: str
    dag_id: str
    criticality: str = Field(max_length=128)
    business_unit: BusinessUnit
    task_id: str | None = None
    task_status: TaskState | None = None
    task_start_date: datetime | None = None
    task_end_date: datetime | None = None
    task_elapsed_time: str | None = None
    run_id: str | None
    state: DagRunState | None
    logical_date: datetime | None
    start_date: datetime | None
    end_date: datetime | None
    elapsed_time: str | None
    business_date: date | None
    next_run: datetime | None


class DagSearchResponse(MetadataModel):
    items: list[DagRun]
    total_count: TotalCount | None = None


class TaskExecution(MetadataModel):
    state: TaskState
    start_date: datetime | None
    end_date: datetime | None
    duration: str | None = Field(
        pattern=r"^[0-9]{2,}:[0-5][0-9]:[0-5][0-9](\.[0-9]{1,6})?$",
        json_schema_extra={"format": "time"},
    )


class TaskConfiguration(MetadataModel):
    command: str | None
    profile: str | None
    hostname: str | None
    task_type: str | None
    timeout_seconds: int | None = Field(ge=0)
    owner: str | None = None
    description: str | None = None
    category: str | None = None
    citicalPath: str | None = None
    slo: str | None = None
    severity: str | None = None
    supportGroup: str | None = None
    runTime: int | None = Field(default=None, ge=0)


class TaskRunHistoryItem(MetadataModel):
    run_id: str
    state: TaskState
    logical_date: datetime | None = None
    start_date: datetime | None
    end_date: datetime | None
    elapsed_time: str | None


class DagHistoryRun(MetadataModel):
    criticality: str = Field(max_length=128)
    run_id: str
    state: DagRunState
    start_date: datetime | None
    end_date: datetime | None
    elapsed_time: str | None


class DagTaskListItem(MetadataModel):
    source: str
    task_id: str
    map_index: int = Field(ge=-1)
    owner: str | None
    comment: str | None
    execution: TaskExecution
    hierarchy_level: int | None = Field(ge=1)


class DagRunTasksDetails(MetadataModel):
    source: str
    dag_id: str
    dag_run_id: str
    items: list[DagTaskListItem]
    pagination: Pagination | None = None
    total_records: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_task_count(self) -> "DagRunTasksDetails":
        if self.pagination is None and self.total_records is None:
            raise ValueError("Either pagination or total_records is required")
        if (
            self.pagination is not None
            and self.total_records is not None
            and self.pagination.total_items != self.total_records
        ):
            raise ValueError("total_records must match pagination.total_items")
        return self


class DagDetails(MetadataModel):
    source: str
    dag_id: str
    business_unit: str | None
    task_id: str
    task_status: TaskState
    metadata: OperationalMetadata
    upstream: list[DependencyReference] = Field(default_factory=list)
    downstream: list[DependencyReference] = Field(default_factory=list)
    history: list[DagHistoryRun] | None = None
    tasks: DagRunTasksDetails | None = None


class TaskDetails(MetadataModel):
    source: str
    task_id: str
    task_status: TaskState
    configuration: TaskConfiguration
    upstream: list[DependencyReference] = Field(default_factory=list)
    downstream: list[DependencyReference] = Field(default_factory=list)
    history: list[TaskRunHistoryItem] | None = None

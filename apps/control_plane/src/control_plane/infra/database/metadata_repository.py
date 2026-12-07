"""Database access for the read-only DAG metadata API."""

from collections.abc import Mapping
from datetime import UTC, datetime, time
from datetime import date as Date
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from control_plane.api.schemas.metadata import (
    DagDetails,
    DagRun,
    TaskDetails,
    TotalCount,
)
from control_plane.config.settings import get_settings


class MetadataRepository:
    """Data access for the read-only DAG metadata API."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def search_dags(
        self,
        *,
        dag_pattern: str,
        date: Date,
        business_unit: str | None,
        task_id: str | None,
        application_id: str | None,
        dag_run_status: str | None,
        page: int,
        limit: int,
    ) -> tuple[list[DagRun], TotalCount]:
        settings = get_settings()
        result = await self._session.execute(
            text(
                f"SELECT * FROM {settings.db_schema}.{settings.db_dag_info_function}"
                "(:dag_pattern, :date)"
            ),
            {"dag_pattern": dag_pattern, "date": date},
        )
        rows = result.mappings().all()
        items = []
        for row in rows:
            support_group = row["support_group"]
            if business_unit is not None and support_group != business_unit:
                continue
            if task_id is not None:
                task_name = row["task_id"]
                if not isinstance(task_name, str) or not task_name.casefold().startswith(
                    task_id.casefold()
                ):
                    continue
            if application_id is not None and row["application_id"] != application_id:
                continue
            if dag_run_status is not None and row["dag_run_state"] != dag_run_status:
                continue
            items.append(self._to_dag_run(row, business_unit=business_unit))

        total_count = TotalCount(
            total_records=len(items),
            success=sum(item.state == "success" for item in items),
            failed=sum(item.state == "failed" for item in items),
            in_progress=sum(item.state in {"queued", "running"} for item in items),
        )
        start = (page - 1) * limit
        return items[start : start + limit], total_count

    @classmethod
    def _to_dag_run(cls, row: Mapping[str, Any], *, business_unit: str | None) -> DagRun:
        run_start = row["dag_run_start_date"]
        run_end = cls._row_value(row, "dag_run_end_date", "dag_run_end_dae")
        support_group = row["support_group"]
        unit = support_group or business_unit
        source = business_unit or support_group
        business_date = cls._row_value(row, "business_date", "busoness_date")
        logical_date = business_date
        if isinstance(logical_date, Date) and not isinstance(logical_date, datetime):
            logical_date = datetime.combine(logical_date, time.min, tzinfo=UTC)

        return DagRun(
            source=source,
            dag_id=row["dag_id"],
            criticality=row["severity"] or "",
            business_unit=unit,
            task_id=row["task_id"],
            task_status=row["task_state"],
            task_start_date=row["task_start_date"],
            task_end_date=row["task_end_date"],
            task_elapsed_time=cls._elapsed_time(row["task_start_date"], row["task_end_date"]),
            run_id=row["dag_run_id"],
            state=row["dag_run_state"],
            logical_date=logical_date,
            start_date=run_start,
            end_date=run_end,
            elapsed_time=cls._elapsed_time(run_start, run_end),
            business_date=business_date,
            next_run=row["next_run"],
        )

    @staticmethod
    def _elapsed_time(start: datetime | None, end: datetime | None) -> str | None:
        if start is None or end is None:
            return None
        seconds = max(0, int((end - start).total_seconds()))
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02}:{minutes:02}:{seconds:02}"

    @staticmethod
    def _row_value(row: Mapping[str, Any], *names: str) -> Any:
        for name in names:
            if name in row:
                return row[name]
        raise KeyError(f"Database function result is missing required column: {names[0]}")

    async def get_dag_details(self, *, source: str, dag_id: str) -> DagDetails | None:
        return None

    async def get_task_details(
        self, *, source: str, dag_id: str, task_id: str
    ) -> TaskDetails | None:
        return None

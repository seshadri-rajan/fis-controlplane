import type { components } from "../../lib/api/control-plane";
import type { DagSearchItem } from "../../lib/api/metadata";
import type { Dag, DagRun, DagStatus, Task } from "./types";

type Schemas = components["schemas"];

export function dagStatus(state: string | null | undefined): DagStatus {
  if (state == null) return "";
  if (state === "success") return "Success";
  if (state === "failed") return "Failed";
  if (state === "running" || state === "queued") return "In Progress";
  return "Unknown";
}

export function taskStatus(state: string | null | undefined): string {
  if (!state) return "";
  return state.replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function toDag(item: DagSearchItem, id: number): Dag {
  return {
    id,
    source: item.source,
    name: item.dag_id,
    status: dagStatus(item.state),
    dagTaskName: item.task_id ?? "",
    dagTaskStatus: taskStatus(item.task_status),
    businessUnit: item.business_unit ?? "",
    date: item.start_date ?? "",
    duration: item.elapsed_time ?? "",
    owner: "",
    startedBy: "",
    runId: item.run_id ?? "",
    applicationId: "",
    endTime: item.end_date ?? "",
  };
}

export function toTask(item: Schemas["DagTaskListItem"], id: number): Task {
  return {
    id,
    name: item.task_id,
    mapIndex: item.map_index,
    hierarchyLevel: item.hierarchy_level?.toString() ?? "N/A",
    status: taskStatus(item.execution.state),
    dagTaskStatus: taskStatus(item.execution.state),
    owner: item.owner ?? "",
    startTime: item.execution.start_date ?? "",
    endTime: item.execution.end_date ?? "",
    duration: item.execution.duration ?? "",
  };
}

export function toDagRun(run: Schemas["DagHistoryRun"], dag: Dag, id: number): DagRun {
  return {
    id,
    dagId: dag.id,
    source: dag.source,
    runId: run.run_id,
    name: dag.name,
    status: dagStatus(run.state),
    class: dag.businessUnit,
    date: run.start_date ?? "",
    duration: run.elapsed_time ?? "",
    owner: "",
    startedBy: "",
    endTime: run.end_date ?? "",
  };
}

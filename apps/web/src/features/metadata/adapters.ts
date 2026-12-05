import type { components } from "../../lib/api/control-plane";
import type { MetadataSearchItem } from "../../lib/api/metadata";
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

export function toDag(item: MetadataSearchItem, id: number): Dag {
  const taskId = item.resultType === "task" ? item.task_id : null;
  const isTask = taskId != null;
  const status = taskStatus(item.task_status) || "N/A";
  return {
    id,
    source: item.source,
    name: item.dag_id,
    status: dagStatus(item.state),
    criticality: item.criticality,
    dagTaskName: taskId ?? "N/A",
    dagTaskStatus: isTask ? status : "N/A",
    businessUnit: item.business_unit ?? "",
    date: (isTask ? item.task_start_date : item.start_date) ?? "",
    duration: (isTask ? item.task_elapsed_time : item.elapsed_time) ?? "",
    owner: "",
    startedBy: "",
    runId: item.run_id ?? "",
    applicationId: "",
    endTime: item.end_date ?? "",
    dagStartTime: item.start_date ?? "",
    dagDuration: item.elapsed_time ?? "",
    task: isTask ? {
      id,
      name: taskId,
      hierarchyLevel: "N/A",
      status,
      dagTaskStatus: status,
      owner: "",
      startTime: item.task_start_date ?? "",
      endTime: item.task_end_date ?? "",
      duration: item.task_elapsed_time ?? "",
    } : undefined,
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

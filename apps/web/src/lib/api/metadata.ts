import { request } from "./client";
import type { components } from "./control-plane";

type Schemas = components["schemas"];
export type DagSearchItem = Schemas["DagRun"];
export type MetadataSearchItem = DagSearchItem & { resultType: "dag" | "task" };
export type DagMetadata = Schemas["DagDetails"];
export type TaskMetadata = Schemas["TaskDetails"];

export type MetadataSearch = {
  name: string;
  businessUnit: string;
  applicationId: string;
  date: string;
};

export function localToday(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

function patternForName(value: string): string {
  const name = value.trim();
  return name.length >= 5 ? `${name.slice(0, 5)}%` : name;
}

function timestamp(value: string | null): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function isNewer(candidate: DagSearchItem, current: DagSearchItem, resultType: "dag" | "task"): boolean {
  const candidateHasRun = candidate.run_id !== null;
  const currentHasRun = current.run_id !== null;
  if (candidateHasRun !== currentHasRun) return candidateHasRun;

  const candidateStart = (resultType === "task" ? timestamp(candidate.task_start_date ?? null) : null) ??
    timestamp(candidate.start_date);
  const currentStart = (resultType === "task" ? timestamp(current.task_start_date ?? null) : null) ??
    timestamp(current.start_date);
  if (candidateHasRun && candidateStart === null && currentStart !== null) return true;
  if (currentHasRun && currentStart === null && candidateStart !== null) return false;
  if (candidateStart !== currentStart && candidateStart !== null && currentStart !== null) {
    return candidateStart > currentStart;
  }

  const candidateEnd = timestamp(candidate.end_date);
  const currentEnd = timestamp(current.end_date);
  if (candidateEnd !== currentEnd && candidateEnd !== null && currentEnd !== null) {
    return candidateEnd > currentEnd;
  }

  const candidateLogical = timestamp(candidate.logical_date);
  const currentLogical = timestamp(current.logical_date);
  return candidateLogical !== null &&
    (currentLogical === null || candidateLogical > currentLogical);
}

async function searchPages(params: URLSearchParams, signal?: AbortSignal): Promise<DagSearchItem[]> {
  const items: DagSearchItem[] = [];
  let page = 1;
  while (true) {
    params.set("page", String(page));
    params.set("limit", "200");
    const result = await request<Schemas["DagSearchResponse"]>(`/v1/dags?${params}`, { signal });
    items.push(...result.items);
    if (result.total_count) {
      if (items.length >= result.total_count.total_records) return items;
      if (result.items.length === 0) throw new Error("The metadata API returned an incomplete page.");
    } else if (result.items.length < 200) {
      return items;
    }
    page += 1;
  }
}

export async function searchMetadata(filters: MetadataSearch, signal?: AbortSignal): Promise<MetadataSearchItem[]> {
  const base = new URLSearchParams();
  base.set("date", filters.date);
  if (filters.businessUnit) base.set("business_unit", filters.businessUnit);
  if (filters.applicationId) base.set("application_id", filters.applicationId);

  const name = filters.name.trim();
  const namePattern = patternForName(name);
  const queries = name
    ? [
        { dag_pattern: namePattern },
        { dag_pattern: "%", task_id: name.length >= 5 ? name.slice(0, 5) : name },
      ].map((search) => {
        const params = new URLSearchParams(base);
        for (const [key, value] of Object.entries(search)) params.set(key, value);
        return params;
      })
    : [new URLSearchParams(base)];
  if (!name) queries[0].set("dag_pattern", "%");
  const pages = await Promise.all(queries.map((params) => searchPages(params, signal)));
  const unique = new Map<string, MetadataSearchItem>();
  for (const [index, rows] of pages.entries()) {
    const resultType = index === 0 ? "dag" : "task";
    for (const item of rows) {
      if (resultType === "task" && !item.task_id) continue;
      const key = JSON.stringify([resultType, item.source, item.dag_id, resultType === "task" ? item.task_id : null]);
      const previous = unique.get(key);
      if (!previous || isNewer(item, previous, resultType)) {
        unique.set(key, { ...item, resultType });
      }
    }
  }
  return [...unique.values()].sort(
    (a, b) => a.source.localeCompare(b.source) || a.dag_id.localeCompare(b.dag_id) ||
      a.resultType.localeCompare(b.resultType) || (a.task_id ?? "").localeCompare(b.task_id ?? ""),
  );
}
export function getDagMetadata(source: string, dagId: string, signal?: AbortSignal): Promise<DagMetadata> {
  return request(
    `/v1/${encodeURIComponent(source)}/dags/${encodeURIComponent(dagId)}`,
    { signal },
  );
}

export function getTaskMetadata(
  source: string, dagId: string, taskId: string, signal?: AbortSignal,
): Promise<TaskMetadata> {
  return request(
    `/v1/${encodeURIComponent(source)}/dags/${encodeURIComponent(dagId)}` +
      `/tasks/${encodeURIComponent(taskId)}`,
    { signal },
  );
}

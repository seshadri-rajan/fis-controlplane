import { request } from "./client";
import type { components } from "./control-plane";

type Schemas = components["schemas"];
export type DagSearchItem = Schemas["DagRun"];
export type DagMetadata = Schemas["DagDetails"];
export type TaskMetadata = Schemas["TaskDetails"];

export type MetadataSearch = {
  name: string;
  businessUnit: string;
  applicationId: string;
};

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

export async function searchMetadata(filters: MetadataSearch, signal?: AbortSignal): Promise<DagSearchItem[]> {
  const base = new URLSearchParams();
  if (filters.businessUnit) base.set("business_unit", filters.businessUnit);
  if (filters.applicationId) base.set("application_id", filters.applicationId);

  const name = filters.name;
  const queries = name
    ? ["dag_id", "task_id"].map((key) => {
        const params = new URLSearchParams(base);
        params.set(key, name);
        return params;
      })
    : [base];
  const pages = await Promise.all(queries.map((params) => searchPages(params, signal)));
  const unique = new Map<string, DagSearchItem>();
  for (const item of pages.flat()) {
    const key = JSON.stringify([item.source, item.dag_id]);
    const previous = unique.get(key);
    if (!previous || (!previous.task_id && item.task_id)) {
      unique.set(key, item);
    }
  }
  return [...unique.values()].sort(
    (a, b) => a.source.localeCompare(b.source) || a.dag_id.localeCompare(b.dag_id),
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

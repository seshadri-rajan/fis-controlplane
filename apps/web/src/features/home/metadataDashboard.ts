import { getDagMetadata, localToday, searchMetadata } from "../../lib/api/metadata";
import type { DagMetadata, DagSearchItem } from "../../lib/api/metadata";
import type { RunRecord } from "../../lib/api/proposed";
import { buildDashboard, isFinished, toRun } from "./runModel";
import type { Dashboard, Run } from "./runModel";

type DetailResult =
  | { item: DagSearchItem; details: DagMetadata; error?: never }
  | { item: DagSearchItem; details?: never; error: string };

export type MetadataDashboard = {
  dashboard: Dashboard;
  warnings: string[];
  withoutRuns: number;
};

async function loadDetails(items: DagSearchItem[], signal?: AbortSignal): Promise<DetailResult[]> {
  const results: DetailResult[] = new Array(items.length);
  let next = 0;
  async function worker() {
    while (next < items.length) {
      const index = next++;
      const item = items[index];
      try {
        const details = await getDagMetadata(item.source, item.dag_id, signal);
        if (details.source !== item.source || details.dag_id !== item.dag_id) {
          throw new Error("The details response identifies a different DAG.");
        }
        results[index] = { item, details };
      } catch (error) {
        if (signal?.aborted) throw error;
        results[index] = {
          item,
          error: error instanceof Error ? error.message : "DAG details request failed.",
        };
      }
    }
  }
  await Promise.all(Array.from({ length: Math.min(items.length, 8) }, () => worker()));
  return results;
}

function baseRecord(item: DagSearchItem): RunRecord {
  return { source: item.source, business_unit: item.business_unit, dag_id: item.dag_id };
}

export async function loadMetadataDashboard(signal?: AbortSignal): Promise<MetadataDashboard> {
  const items = await searchMetadata(
    { name: "", businessUnit: "", applicationId: "", date: localToday() },
    signal,
  );
  const withRuns = items.filter((item) => item.run_id !== null);
  const details = await loadDetails(withRuns, signal);
  const records: RunRecord[] = [];
  const warnings: string[] = [];
  const histories = new Map<string, Run[]>();

  for (const result of details) {
    const { item } = result;
    const base = baseRecord(item);
    records.push({
      ...base, type: "DAG", state: item.state, start_date: item.start_date,
      end_date: item.end_date, elapsed_time: item.elapsed_time, business_date: item.business_date,
    });
    const label = `${item.source}/${item.dag_id}`;
    if (result.error !== undefined) {
      warnings.push(`${label}: details unavailable (${result.error}).`);
      continue;
    }
    const detail = result.details;
    if (detail.history == null) {
      warnings.push(`${label}: run history was not supplied.`);
    } else {
      const runs = detail.history
        .filter((run) => run.run_id !== item.run_id)
        .map((run) => toRun({
          ...base, type: "DAG", state: run.state, start_date: run.start_date,
          end_date: run.end_date, elapsed_time: run.elapsed_time,
        }))
        .filter((run): run is Run => run !== null)
        .sort((a, b) => (a.startMs ?? -Infinity) - (b.startMs ?? -Infinity));
      histories.set(JSON.stringify([item.source, item.dag_id]), runs);
    }
    if (!detail.tasks) {
      warnings.push(`${label}: task information was not supplied.`);
    } else if (
      detail.tasks.source !== item.source ||
      detail.tasks.dag_id !== item.dag_id ||
      detail.tasks.dag_run_id !== item.run_id
    ) {
      warnings.push(`${label}: task information belongs to a different DAG or run.`);
    } else {
      const total = detail.tasks.total_records ?? detail.tasks.pagination?.total_items;
      if (total == null || total > detail.tasks.items.length) {
        warnings.push(`${label}: only ${detail.tasks.items.length} of ${total ?? "an unknown number of"} tasks were returned.`);
      }
      if (detail.tasks.items.some((task) => task.map_index !== -1)) {
        warnings.push(`${label}: mapped task instances are grouped by task name.`);
      }
      for (const task of detail.tasks.items) {
        if (task.source !== item.source) {
          warnings.push(`${label}: task ${task.task_id} belongs to a different source and was excluded.`);
          continue;
        }
        records.push({
          ...base, type: "Task", task_id: task.task_id, state: task.execution.state,
          start_date: task.execution.start_date, end_date: task.execution.end_date,
          elapsed_time: task.execution.duration, business_date: item.business_date,
        });
      }
    }
  }

  const dashboard = buildDashboard(records);
  for (const row of dashboard.dags) {
    const previousRuns = histories.get(JSON.stringify([row.source, row.dagId])) ?? [];
    row.recent = [...previousRuns, row.latest].slice(-10);
    row.previous = isFinished(row.latest.state)
      ? null
      : [...previousRuns].reverse().find((run) => isFinished(run.state)) ?? null;
  }
  return { dashboard, warnings, withoutRuns: items.length - withRuns.length };
}

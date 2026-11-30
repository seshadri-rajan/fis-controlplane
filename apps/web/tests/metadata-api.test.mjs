import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";

let server;
let api;
let adapters;

before(async () => {
  server = await createServer({ server: { middlewareMode: true }, appType: "custom" });
  api = await server.ssrLoadModule("/src/lib/api/metadata.ts");
  adapters = await server.ssrLoadModule("/src/features/metadata/adapters.ts");
  globalThis.sessionStorage = {
    getItem: () => JSON.stringify({ token: "test-token", user: {} }),
  };
});

after(async () => {
  await server.close();
});

test("search queries DAG and task names, follows pages, and deduplicates by source", async () => {
  const calls = [];
  const item = (source, dagId, taskId = null) => ({
    source,
    dag_id: dagId,
    business_unit: "FFIO",
    run_id: "run-1",
    state: "success",
    criticality: "High",
    start_date: null,
    end_date: null,
    elapsed_time: null,
    ...(taskId ? { task_id: taskId } : {}),
  });
  globalThis.fetch = async (path, options) => {
    const url = new URL(path, "http://localhost");
    calls.push(url);
    assert.equal(options.headers.Authorization, "Bearer test-token");
    const taskSearch = url.searchParams.has("task_id");
    const page = Number(url.searchParams.get("page"));
    const rows = taskSearch ? [item("FFIO", "alpha", "task-a")] :
      page === 1 ? [item("FFIO", "alpha")] : [item("AMT", "alpha")];
    return Response.json({ items: rows, total_count: { total_records: taskSearch ? 1 : 2 } });
  };

  const result = await api.searchMetadata({ name: "alpha & beta", businessUnit: "FFIO", applicationId: "app" });
  assert.equal(calls.length, 3);
  assert.ok(calls.every((url) => url.searchParams.get("business_unit") === "FFIO"));
  assert.ok(calls.every((url) => url.searchParams.get("application_id") === "app"));
  assert.ok(calls.some((url) => url.searchParams.get("dag_id") === "alpha & beta"));
  assert.ok(calls.some((url) => url.searchParams.get("task_id") === "alpha & beta"));
  assert.equal(result.length, 2);
  const ffio = result.find((row) => row.source === "FFIO");
  assert.equal(ffio.task_id, "task-a");
  assert.equal(adapters.toDag(ffio, 0).runId, "run-1");
  assert.equal(adapters.toDag(ffio, 0).date, "");
});

test("search follows full pages when the optional total count is absent", async () => {
  const pages = [];
  globalThis.fetch = async (path) => {
    const page = Number(new URL(path, "http://localhost").searchParams.get("page"));
    pages.push(page);
    const size = page === 1 ? 200 : 1;
    return Response.json({
      items: Array.from({ length: size }, (_, index) => ({
        source: "FFIO",
        dag_id: `dag-${page}-${index}`,
      })),
    });
  };
  const result = await api.searchMetadata({ name: "", businessUnit: "", applicationId: "" });
  assert.deepEqual(pages, [1, 2]);
  assert.equal(result.length, 201);
});

test("search displays run fields as blank for a DAG without runs", async () => {
  globalThis.fetch = async () => Response.json({
    items: [{
      source: "FFIO",
      dag_id: "no-runs",
      criticality: "",
      business_unit: "FFIO",
      run_id: null,
      state: null,
      logical_date: null,
      start_date: null,
      end_date: null,
      elapsed_time: null,
      business_date: null,
      next_run: null,
    }],
    total_count: { total_records: 1 },
  });
  const [item] = await api.searchMetadata({ name: "", businessUnit: "", applicationId: "" });
  const dag = adapters.toDag(item, 0);
  assert.equal(dag.name, "no-runs");
  assert.equal(dag.runId, "");
  assert.equal(dag.status, "");
  assert.equal(dag.date, "");
  assert.equal(dag.duration, "");
});

test("DAG and task details use source-first DAG-scoped routes", async () => {
  const calls = [];
  globalThis.fetch = async (path) => {
    calls.push(new URL(path, "http://localhost"));
    return Response.json({ message: "Unavailable" }, { status: 503 });
  };
  await assert.rejects(api.getDagMetadata("A B", "dag#1"), /Unavailable/);
  await assert.rejects(api.getTaskMetadata("A B", "dag#1", "task#1"), /Unavailable/);
  assert.equal(calls[0].pathname, "/v1/A%20B/dags/dag%231");
  assert.equal(calls[1].pathname, "/v1/A%20B/dags/dag%231/tasks/task%231");
  assert.equal(calls[1].search, "");
});

test("search reports incomplete pagination instead of returning partial results", async () => {
  globalThis.fetch = async () => Response.json({
    items: [],
    total_count: { total_records: 1 },
  });
  await assert.rejects(
    api.searchMetadata({ name: "", businessUnit: "FFIO", applicationId: "" }),
    /incomplete page/,
  );
});

import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";

let server;
let api;
let adapters;
let home;

before(async () => {
  process.env.VITE_AUTH_ENABLED = "true";
  server = await createServer({
    server: { middlewareMode: true, hmr: false },
    optimizeDeps: { noDiscovery: true },
    appType: "custom",
  });
  api = await server.ssrLoadModule("/src/lib/api/metadata.ts");
  adapters = await server.ssrLoadModule("/src/features/metadata/adapters.ts");
  home = await server.ssrLoadModule("/src/features/home/metadataDashboard.ts");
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

test("home loads metadata details, retains run history, and filters by business unit", async () => {
    const calls = [];
    const item = (dag, run, unit) => ({
      source: "source-one", dag_id: dag, business_unit: unit, run_id: run,
      state: run ? "running" : null, start_date: "2026-12-02T10:00:00Z",
      end_date: null, elapsed_time: null, business_date: "2026-12-02",
    });
    globalThis.fetch = async (path) => {
      const url = new URL(path, "http://localhost");
      calls.push(url.pathname);
      if (url.pathname === "/v1/dags") {
        return Response.json({
          items: [item("dag-a", "run-2", "FFIO"), item("dag-b", null, "AMT")],
          total_count: { total_records: 2 },
        });
      }
      return Response.json({
        source: "source-one", dag_id: "dag-a",
        history: [
          { run_id: "run-1", state: "failed", start_date: "2026-12-01T10:00:00Z",
            end_date: "2026-12-01T10:01:00Z", elapsed_time: "00:01:00" },
          { run_id: "run-2", state: "running", start_date: "2026-12-02T10:00:00Z",
            end_date: null, elapsed_time: null },
        ],
        tasks: {
          source: "source-one", dag_id: "dag-a", dag_run_id: "run-2", total_records: 1,
          items: [{
            source: "source-one", task_id: "extract", map_index: -1,
            execution: { state: "success", start_date: "2026-12-02T10:00:30Z",
              end_date: "2026-12-02T10:01:00Z", duration: "00:00:30" },
          }],
        },
      });
    };
    const result = await home.loadMetadataDashboard();
    assert.deepEqual(calls, ["/v1/dags", "/v1/source-one/dags/dag-a"]);
    assert.equal(result.withoutRuns, 1);
    assert.deepEqual(result.warnings, []);
    assert.deepEqual(result.dashboard.businessUnits, ["FFIO"]);
    const row = result.dashboard.dags[0];
    assert.equal(row.source, "source-one");
    assert.equal(row.businessUnit, "FFIO");
    assert.equal(row.latest.state, "running");
    assert.deepEqual(row.recent.map((run) => run.state), ["failed", "running"]);
    assert.equal(row.previous.state, "failed");
    assert.equal(row.tasks[0].taskId, "extract");
    assert.equal(row.tasks[0].businessUnit, "FFIO");
  });

test("home reports failed or mismatched details and does not invent task data", async () => {
    const items = ["missing", "different"].map((dag_id) => ({
      source: "FFIO", dag_id, business_unit: "AMT", run_id: "current",
      state: "success", start_date: null, end_date: null, elapsed_time: null, business_date: null,
    }));
    globalThis.fetch = async (path) => {
      const url = new URL(path, "http://localhost");
      if (url.pathname === "/v1/dags") {
        return Response.json({ items, total_count: { total_records: items.length } });
      }
      if (url.pathname.endsWith("/missing")) {
        return Response.json({ message: "Unavailable" }, { status: 503 });
      }
      return Response.json({
        source: "FFIO", dag_id: "different", history: null,
        tasks: { source: "FFIO", dag_id: "different", dag_run_id: "old", items: [], total_records: 5 },
      });
    };
    const result = await home.loadMetadataDashboard();
    assert.equal(result.dashboard.dags.length, 2);
    assert.equal(result.dashboard.taskCount, 0);
    assert.ok(result.warnings.some((warning) => warning.includes("Unavailable")));
    assert.ok(result.warnings.some((warning) => warning.includes("run history was not supplied")));
    assert.ok(result.warnings.some((warning) => warning.includes("different DAG or run")));
});

test("home limits detail concurrency and warns about partial and mapped task lists", async () => {
      let active = 0;
      let maximum = 0;
      const items = Array.from({ length: 17 }, (_, i) => ({
        source: "source", dag_id: `dag-${i}`, business_unit: "unit", run_id: "run",
        state: "running", start_date: null, end_date: null, elapsed_time: null, business_date: null,
      }));
      globalThis.fetch = async (path) => {
        const url = new URL(path, "http://localhost");
        if (url.pathname === "/v1/dags") {
          return Response.json({ items, total_count: { total_records: items.length } });
        }
        active++;
        maximum = Math.max(maximum, active);
        await new Promise((resolve) => setTimeout(resolve, 5));
        active--;
        const dag_id = url.pathname.split("/").pop();
        return Response.json({
          source: "source", dag_id, history: [],
          tasks: {
            source: "source", dag_id, dag_run_id: "run", total_records: 2,
            items: [{
              source: "source", task_id: "mapped", map_index: 0,
              execution: { state: "failed", start_date: null, end_date: null, duration: null },
            }],
          },
        });
      };
      const result = await home.loadMetadataDashboard();
      assert.equal(result.dashboard.dags.length, 17);
      assert.equal(maximum, 8);
      assert.ok(result.warnings.some((warning) => warning.includes("only 1 of 2")));
      assert.ok(result.warnings.some((warning) => warning.includes("mapped task instances")));
});

test("home propagates search failures and cancelled detail requests", async () => {
      globalThis.fetch = async () => Response.json({ message: "Unavailable" }, { status: 503 });
      await assert.rejects(home.loadMetadataDashboard(), /Unavailable/);

      const controller = new AbortController();
      globalThis.fetch = async (path) => {
        if (new URL(path, "http://localhost").pathname === "/v1/dags") {
          return Response.json({
            items: [{ source: "source", dag_id: "dag", run_id: "run", state: "running" }],
            total_count: { total_records: 1 },
          });
        }
        controller.abort();
        throw new DOMException("Aborted", "AbortError");
      };
      await assert.rejects(home.loadMetadataDashboard(controller.signal), { name: "AbortError" });
});

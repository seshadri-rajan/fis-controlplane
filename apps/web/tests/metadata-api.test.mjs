import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

let server;
let api;
let adapters;
let home;
let ResultsPanel;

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
  ResultsPanel = (await server.ssrLoadModule("/src/features/metadata/ResultsPanel.tsx")).default;
  globalThis.sessionStorage = {
    getItem: () => JSON.stringify({ token: null, user: {}, kind: "development-demo" }),
  };
});

after(async () => {
  await server.close();
});

test("search uses five-character prefixes, follows pages, and keeps DAG and task results separately", async () => {
  const calls = [];
  const item = (source, dagId, taskId = null, startDate = null, runId = "run-1") => ({
    source,
    dag_id: dagId,
    business_unit: "FFIO",
    run_id: runId,
    state: "success",
    criticality: "High",
    start_date: startDate,
    end_date: null,
    elapsed_time: null,
    ...(taskId ? { task_id: taskId } : {}),
  });
  globalThis.fetch = async (path, options) => {
    const url = new URL(path, "http://localhost");
    calls.push(url);
    assert.equal(options.headers.Authorization, undefined);
    const taskSearch = url.searchParams.has("task_id");
    const page = Number(url.searchParams.get("page"));
    const rows = taskSearch
      ? [
          { ...item("FFIO", "alpha", "task-a", "2026-12-05T10:00:00Z", "run-1"),
            task_status: "failed", task_start_date: "2026-12-05T10:01:00Z", task_elapsed_time: "00:00:10" },
          { ...item("FFIO", "alpha", "task-a", "2026-12-05T12:00:00Z", "run-2"),
            task_status: "success", task_start_date: "2026-12-05T12:01:00Z", task_elapsed_time: "00:00:20" },
          { ...item("FFIO", "alpha", "task-b", "2026-12-05T12:00:00Z", "run-2"),
            task_status: "running" },
        ]
      : page === 1
        ? [item("FFIO", "alpha", null, "2026-12-05T10:00:00Z")]
        : [item("AMT", "alpha", null, "2026-12-05T11:00:00Z")];
    return Response.json({ items: rows, total_count: { total_records: taskSearch ? 3 : 2 } });
  };

  const result = await api.searchMetadata({
    name: "alpha & beta",
    businessUnit: "FFIO",
    applicationId: "app",
    date: "2026-12-05",
  });
  assert.equal(calls.length, 3);
  assert.ok(calls.every((url) => url.searchParams.get("date") === "2026-12-05"));
  assert.ok(calls.every((url) => url.searchParams.get("business_unit") === "FFIO"));
  assert.ok(calls.every((url) => url.searchParams.get("application_id") === "app"));
  assert.ok(calls.some((url) => url.searchParams.get("dag_pattern") === "alpha%"));
  assert.ok(calls.some((url) => url.searchParams.get("dag_pattern") === "%"));
  assert.ok(calls.some((url) => url.searchParams.get("task_id") === "alpha"));
  assert.equal(result.length, 4);
  const ffio = result.find((row) => row.source === "FFIO" && row.resultType === "dag");
  assert.equal(ffio.run_id, "run-1");
  const mapped = adapters.toDag(ffio, 0);
  assert.equal(mapped.date, "2026-12-05T10:00:00Z");
  assert.equal(mapped.criticality, "High");
  assert.equal(mapped.dagTaskName, "N/A");
  assert.equal(mapped.dagTaskStatus, "N/A");
  const task = result.find((row) => row.resultType === "task" && row.task_id === "task-a");
  assert.equal(task.run_id, "run-2");
  const mappedTask = adapters.toDag(task, 1);
  assert.equal(mappedTask.dagTaskName, "task-a");
  assert.equal(mappedTask.dagTaskStatus, "Success");
  assert.equal(mappedTask.date, "2026-12-05T12:01:00Z");
  assert.equal(mappedTask.duration, "00:00:20");
  assert.equal(mappedTask.dagStartTime, "2026-12-05T12:00:00Z");
  assert.ok(result.some((row) => row.resultType === "task" && row.task_id === "task-b"));
  const html = renderToStaticMarkup(React.createElement(
    QueryClientProvider,
    { client: new QueryClient() },
    React.createElement(ResultsPanel, {
      filteredData: [mapped, mappedTask],
      selectedDag: null,
      onSelectDag: () => {},
      onCloseDrawer: () => {},
    }),
  ));
  for (const label of ["DAG STATUS", "DAG NAME", "CRITICALITY", "TASK NAME",
    "TASK STATUS", "BUSINESS UNIT", "START TIME", "DURATION"]) {
    assert.ok(html.includes(label), `missing column ${label}`);
  }
  assert.match(html, /<button[^>]*>task-a<\/button>/);
  assert.match(html, />Success<\/span>/);
  assert.ok(html.includes("00:00:20"));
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
  const result = await api.searchMetadata({
    name: "", businessUnit: "", applicationId: "", date: "2026-12-05",
  });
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
  const [item] = await api.searchMetadata({
    name: "", businessUnit: "", applicationId: "", date: "2026-12-05",
  });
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
    api.searchMetadata({
      name: "", businessUnit: "FFIO", applicationId: "", date: "2026-12-05",
    }),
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

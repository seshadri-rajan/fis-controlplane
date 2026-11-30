import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";
import { setupServer } from "msw/node";

let server;
let client;
let format;
let runModel;
let mockRuns;
let mockApi;
let handlers;

before(async () => {
  globalThis.location = new URL("http://localhost");
  server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: "custom" });
  client = await server.ssrLoadModule("/src/lib/api/client.ts");
  format = await server.ssrLoadModule("/src/features/home/format.ts");
  runModel = await server.ssrLoadModule("/src/features/home/runModel.ts");
  mockRuns = await server.ssrLoadModule("/src/lib/api/mocks/runHistory.ts");
  handlers = await server.ssrLoadModule("/src/lib/api/mocks/handlers.ts");
  mockApi = setupServer(...handlers.handlers);
  mockApi.listen({ onUnhandledRequest: "error" });
  globalThis.sessionStorage = { getItem: () => null };
});

after(async () => {
  mockApi.close();
  await server.close();
});

test("calendar amendments send ISO dates without reordering", async () => {
  let sent;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (_path, options) => {
    sent = JSON.parse(options.body);
    return Response.json(sent);
  };
  try {
    const body = client.toWriteRequest({ calendarName: "cal", status: "ACTIVE" }, ["2028-02-29"]);
    await client.updateCalendar("cal", body);
    assert.deepEqual(sent.dates, ["2028-02-29"]);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("business dates and historical timestamps display ISO dates", () => {
  const normalized = runModel.parseBusinessDate("260817");
  assert.equal(format.formatBusinessDate(normalized, "260817"), "2026-08-17");
  const previous = new Date(2026, 7, 17, 14, 5).getTime();
  const now = new Date(2026, 7, 18, 14, 5).getTime();
  assert.match(format.formatClock(previous, now), /^2026-08-17, /);
});

test("mock run history emits ISO business dates", () => {
  const records = mockRuns.buildRunHistory(new Date(2026, 7, 18, 14, 5).getTime());
  assert.ok(records.length > 0);
  assert.ok(records.every((record) => /^\d{4}-\d{2}-\d{2}$/.test(record.business_date)));
});

test("mock calendar updates accept ISO dates and reject the legacy format", async () => {
  const stored = new Map([
    ["msw-mock-calendars-v4", JSON.stringify([
      { calendarName: "cal", uploaded: true, status: "ACTIVE", dates: [] },
    ])],
  ]);
  globalThis.sessionStorage = {
    getItem: (key) => stored.get(key) ?? null,
    setItem: (key, value) => stored.set(key, value),
  };
  const update = (dates) => fetch("http://localhost/v1/calendars/cal/update", {
    method: "PATCH",
    headers: {
      Authorization: `Bearer mock-token-${handlers.MOCK_USERS[0].id}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ calendarName: "cal", status: "ACTIVE", dates }),
  });
  const iso = `${new Date().getFullYear() + 1}-12-25`;
  const response = await update([iso]);
  assert.equal(response.status, 200);
  assert.deepEqual((await response.json()).dates, [iso]);
  assert.equal((await update(["25-12-2028"])).status, 400);
});
